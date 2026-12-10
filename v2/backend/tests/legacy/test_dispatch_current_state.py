"""Current task reads stay independent of historical replay."""
import sqlite3

import pytest

from app.research_lab import team_dispatch as dispatch
from team_primary_fixture import current_primary
from test_team_dispatch import inputs


def test_current_reads_and_duplicate_dispatch_do_not_replay(monkeypatch):
    with sqlite3.connect(':memory:') as db:
        published = current_primary(db, 'current', **inputs())
        task_id = published['task_ids']['data']
        packet = dispatch.dispatch(db, 'current', task_id)
        expected = dispatch._state(dispatch._history(db, 'current'))

        def forbidden(*args, **kwargs):
            raise AssertionError('ordinary current read replayed history')

        monkeypatch.setattr(dispatch, '_history', forbidden)
        monkeypatch.setattr(dispatch, '_state', forbidden)
        assert dispatch.status(db, 'current') == expected
        assert dispatch.dispatch(db, 'current', task_id) == packet


def test_current_state_and_request_follow_transaction_rollback():
    with sqlite3.connect(':memory:') as db:
        published = current_primary(db, 'current', **inputs())
        before = dispatch.status(db, 'current')
        task_id = published['task_ids']['data']
        db.commit()
        dispatch.dispatch(db, 'current', task_id)
        assert dispatch.status(db, 'current')['tasks'][task_id]['state'] == 'dispatched'
        db.rollback()
        assert dispatch.status(db, 'current') == before
        assert task_id not in dispatch._current(db, 'current')['requests']


def test_missing_current_requires_explicit_initialization():
    with sqlite3.connect(':memory:') as db:
        current_primary(db, 'current', **inputs())
        expected = dispatch.status(db, 'current')
        db.execute('DROP TABLE dispatch_current')
        with pytest.raises(dispatch.CurrentDispatchRequired):
            dispatch.status(db, 'current')
        assert dispatch.initialize_current_state(db, 'current') == expected
        db.execute("UPDATE dispatch_current SET digest='invalid'")
        with pytest.raises(dispatch.CurrentDispatchRequired):
            dispatch.status(db, 'current')


def test_unrelated_task_history_does_not_expand_current_read(monkeypatch):
    with sqlite3.connect(':memory:') as db:
        published = current_primary(db, 'current', **inputs())
        data_id = published['task_ids']['data']
        display_id = published['task_ids']['display']
        packet = dispatch.dispatch(db, 'current', data_id)

        def read_queries():
            queries = []
            db.set_trace_callback(queries.append)
            try:
                assert dispatch.dispatch(db, 'current', data_id) == packet
            finally:
                db.set_trace_callback(None)
            return [query for query in queries if query.startswith('SELECT')]

        before = read_queries()
        old_length = len(dispatch._history(db, 'current'))
        for number in range(5):
            other = dispatch.dispatch(db, 'current', display_id)
            dispatch.checkpoint(db, 'current', display_id, binding=other['binding'],
                progress=dict(summary=f'Checked display option {number}.', evidence_refs=['catalog'],
                              unresolved='Need data.', next_action='continue'))
        assert len(dispatch._history(db, 'current')) == old_length + 10
        assert read_queries() == before


def test_stale_current_head_is_reported_without_replay(monkeypatch):
    with sqlite3.connect(':memory:') as db:
        current_primary(db, 'current', **inputs())
        db.execute("UPDATE dispatch_current SET head='obsolete'")
        def forbidden(*args, **kwargs):
            raise AssertionError('stale current read replayed history')
        monkeypatch.setattr(dispatch, '_history', forbidden)
        with pytest.raises(dispatch.CurrentDispatchRequired, match='journal head'):
            dispatch.status(db, 'current')
