"""Send checks read applied interruption facts without replaying prior decisions."""
from contextlib import closing
import json
import sqlite3

import pytest

from app.research_lab import team_research_rounds as research, specialist_rounds
from test_research_lab_dialogue_u2 import env
from test_round_interruption import published, interrupt, stop


def test_latest_interruption_matches_normal_recording_without_replay(env, tmp_path, monkeypatch):
    with closing(sqlite3.connect(tmp_path/'journal.sqlite')) as db, db:
        project, chain, current = published(env, db)
        assert research.latest_interruption(db, 'v', project) is None
        stop(env, chain)
        recorded = interrupt(env, db, project)['interruption']
        assert recorded['round_id'] == current['round_id']

        def reject_replay(*args, **kwargs):
            raise AssertionError('send check replayed research history')

        monkeypatch.setattr(research, 'rounds', reject_replay)
        monkeypatch.setattr(specialist_rounds, 'history', reject_replay)
        assert research.latest_interruption(db, 'v', project) == recorded
        assert research.latest_interruption(db, 'another-version', project) is None
        assert research.latest_interruption(db, 'v', 'another-project') is None


def test_old_round_interruption_is_not_the_latest_round_fact(monkeypatch):
    # Fixed applied-journal facts exercise lookup scoping independently of owner policy.
    with closing(sqlite3.connect(':memory:')) as db, db:
        specialist_rounds.initialize(db)
        subject = research._subject('v', 'p')
        research._append(db, subject, dict(op='publish', round_id='old'))
        research._append(db, subject, dict(op='interruption', round_id='old', reason='user_stop'))
        assert research.latest_interruption(db, 'v', 'p')['reason'] == 'user_stop'
        research._append(db, subject, dict(op='publish', round_id='new'))
        queries = []
        db.set_trace_callback(queries.append)
        assert research.latest_interruption(db, 'v', 'p') is None
        assert len(queries) == 2
        db.set_trace_callback(None)
        plan = db.execute("EXPLAIN QUERY PLAN SELECT binding,body,seq FROM specialist_rounds "
                          "WHERE subject=? AND json_extract(body,'$.event.op')='publish' "
                          "ORDER BY seq DESC LIMIT 1", ('subject',)).fetchall()
        assert any('research_round_publications' in detail for *_, detail in plan)
        plan = db.execute("EXPLAIN QUERY PLAN SELECT binding,body,seq FROM specialist_rounds "
                          "WHERE subject=? AND json_extract(body,'$.event.op')='interruption' "
                          "AND json_extract(body,'$.event.round_id')=? LIMIT 2", ('subject','round')).fetchall()
        assert any('research_round_interruptions' in detail for *_, detail in plan)


def test_modified_interruption_original_is_rejected():
    with closing(sqlite3.connect(':memory:')) as db, db:
        specialist_rounds.initialize(db)
        subject = research._subject('v', 'p')
        research._append(db, subject, dict(op='publish', round_id='round'))
        binding = research._append(db, subject,
                                   dict(op='interruption', round_id='round', reason='user_stop'))
        row = json.loads(db.execute('SELECT body FROM specialist_rounds WHERE binding=?', (binding,)).fetchone()[0])
        row['event']['reason'] = 'changed'
        db.execute('UPDATE specialist_rounds SET body=? WHERE binding=?', (json.dumps(row), binding))
        with pytest.raises(ValueError, match='registered original'):
            research.latest_interruption(db, 'v', 'p')
