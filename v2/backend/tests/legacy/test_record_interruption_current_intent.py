"""Unchanged user intent avoids replaying prior research work."""
from contextlib import closing
import sqlite3

import pytest

from app.research_lab import team_research_rounds as research, team_dispatch as dispatch
from test_research_lab_dialogue_u2 import env
from test_round_interruption import published, interrupt, stop


def test_unchanged_intent_does_not_replay_rounds_or_publication(env, tmp_path, monkeypatch):
    with closing(sqlite3.connect(tmp_path / 'journal.sqlite')) as db, db:
        project, chain, current = published(env, db)
        before = db.total_changes
        def forbidden(*args, **kwargs):
            raise AssertionError('unchanged intent replayed research history')
        monkeypatch.setattr(research, 'rounds', forbidden)
        monkeypatch.setattr(research, '_publication', forbidden)
        monkeypatch.setattr(dispatch, '_history', forbidden)
        assert interrupt(env, db, project) is None
        assert db.total_changes == before


@pytest.mark.parametrize('change', ['stop', 'intent'])
def test_actual_change_keeps_full_interruption_snapshot(env, tmp_path, change):
    with closing(sqlite3.connect(tmp_path / 'journal.sqlite')) as db, db:
        project, chain, current = published(env, db)
        if change == 'stop':
            stop(env, chain)
        else:
            env.f.answer(project, 'Change the observation period.', expected_epoch=0, targets=['population'])
        interrupted = interrupt(env, db, project)
        assert interrupted['interruption']['reason'] == ('user_stop' if change == 'stop' else 'user_intent_changed')
        assert interrupted['unreceived_task_ids'] == current['task_ids']
        assert interrupted['replies'] == {}
        assert interrupt(env, db, project) == interrupted


def test_applied_review_without_interruption_returns_no_change(env, tmp_path, monkeypatch):
    with closing(sqlite3.connect(tmp_path / 'journal.sqlite')) as db, db:
        project, chain, current = published(env, db)
        # A fixed applied journal fact tests this read shortcut independently of review execution.
        research._append(db, research._subject('v', project), dict(op='review',
            round_id=current['round_id'], phase='applied'))
        def forbidden(*args, **kwargs):
            raise AssertionError('applied unchanged review replayed history')
        monkeypatch.setattr(research, 'rounds', forbidden)
        assert interrupt(env, db, project) is None
