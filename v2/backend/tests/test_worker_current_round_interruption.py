"""The normal resident's interruption poll reads the current applied fact."""
from contextlib import closing
import sqlite3

import pytest

from app.api import research_team_worker as worker
from app.research_lab import specialist_rounds, team_research_rounds as research
from test_research_lab_dialogue_u2 import env
from test_round_interruption import published, interrupt, stop


@pytest.mark.parametrize('stopped', [False, True])
def test_resident_interruption_poll_does_not_replay_decisions(env, monkeypatch, stopped):
    path = env.ws.root / 'team-review-v.sqlite'
    with closing(sqlite3.connect(path)) as db, db:
        project, chain, current = published(env, db)
        if stopped:
            stop(env, chain)
            interrupt(env, db, project)

    def forbidden(*args, **kwargs):
        raise AssertionError('normal worker interruption poll replayed historical research decisions')

    monkeypatch.setattr(research, 'rounds', forbidden)
    monkeypatch.setattr(specialist_rounds, 'read_snapshot', forbidden)
    found = worker._interrupted_round(env.ws.root, dict(project_id=project, review_version='v'))
    if stopped:
        assert found['reason'] == 'user_stop' and found['round_id'] == current['round_id']
    else:
        assert found is None
