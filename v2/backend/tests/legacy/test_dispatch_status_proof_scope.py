"""Dispatch replay reuse stays within the existing transaction proof boundary."""
from copy import deepcopy
import sqlite3

import pytest

from app.research_lab import team_dispatch as dispatch, team_dispatch_summary as summary
from test_team_dispatch import inputs
from team_primary_fixture import current_primary


@pytest.fixture
def case(monkeypatch):
    with sqlite3.connect(':memory:') as db:
        current_primary(db,'p',**inputs())
        db.commit()
        db.execute('BEGIN')
        original = dispatch._state
        counts = dict(replay=0)
        def counted(rows):
            counts['replay'] += 1
            return original(rows)
        monkeypatch.setattr(dispatch,'_state',counted)
        yield db,counts


def test_scope_reuses_success_and_detaches_every_return(case):
    db,counts = case
    with summary.proof_scope(db):
        first = dispatch.status(db,'p')
        expected = deepcopy(first)
        first['tasks'].clear()
        second = dispatch.status(db,'p')
        assert second == expected
        second['task_order'].clear()
        assert dispatch.status(db,'p') == expected
        assert counts['replay'] == 1
    assert dispatch.status(db,'p') == expected
    assert counts['replay'] == 2
    with summary.proof_scope(db):
        dispatch.status(db,'p')
    assert counts['replay'] == 3


def test_journal_write_invalidates_cached_dispatch(case):
    db,counts = case
    with summary.proof_scope(db):
        first = dispatch.status(db,'p')
        task_id = next(key for key,item in first['tasks'].items() if item['state'] == 'ready')
        dispatch.dispatch(db,'p',task_id)
        after_write = counts['replay']
        actual = dispatch.status(db,'p')
        assert actual['tasks'][task_id]['state'] == 'dispatched'
        assert actual['head'] != first['head']
        assert counts['replay'] == after_write+1
        assert dispatch.status(db,'p') == actual
        assert counts['replay'] == after_write+1


def test_failed_replays_are_never_memoized(case,monkeypatch):
    db,counts = case
    def invalid(rows):
        counts['replay'] += 1
        raise ValueError('invalid journal')
    monkeypatch.setattr(dispatch,'_state',invalid)
    with summary.proof_scope(db) as scope:
        for _ in range(2):
            with pytest.raises(ValueError,match='invalid journal'):
                dispatch.status(db,'p')
        assert ('dispatch_state','p') not in scope['memo']
    assert counts['replay'] == 2


@pytest.mark.parametrize('damage',['commit','rollback','savepoint'])
def test_commit_or_replaced_transaction_invalidates_whole_scope(case,damage):
    db,_ = case
    with pytest.raises(ValueError,match='snapshot changed'):
        with summary.proof_scope(db) as scope:
            dispatch.status(db,'p')
            if damage == 'savepoint':
                db.execute('RELEASE SAVEPOINT '+scope['savepoint'])
            else:
                getattr(db,damage)()
                db.execute('BEGIN')
    assert scope['memo'] == {}
    with summary.proof_scope(db):
        dispatch.status(db,'p')
