"""Replay reuse is confined to an owned view and invalidated by journal writes."""
import sqlite3

from app.research_lab import specialist_rounds, team_owner_work as owner


def test_replay_scope_detaches_results_and_invalidates_after_write(tmp_path, monkeypatch):
    path = tmp_path / 'journal.sqlite'
    with sqlite3.connect(path) as db:
        db.execute('CREATE TABLE facts(value)')
    calls = []
    def reconstruct(db, version, identifier):
        calls.append(identifier)
        return dict(steps=[db.execute('SELECT count(*) FROM facts').fetchone()[0]])
    monkeypatch.setattr(owner, '_replay', reconstruct)
    with specialist_rounds.read_snapshot(path) as db:
        first = owner.replay(db, 'version', 'owner')
        first['steps'].append('caller mutation')
        assert owner.replay(db, 'version', 'owner') == dict(steps=[0])
        assert calls == ['owner']
    with sqlite3.connect(path) as db:
        db.execute('BEGIN IMMEDIATE')
        with owner.summary.proof_scope(db):
            assert owner.replay(db, 'version', 'owner') == dict(steps=[0])
            owner.replay(db, 'version', 'owner')
            assert len(calls) == 2
            db.execute('INSERT INTO facts VALUES (1)')
            assert owner.replay(db, 'version', 'owner') == dict(steps=[1])
            assert len(calls) == 3
    with sqlite3.connect(path) as db:
        owner.replay(db, 'version', 'owner')
        owner.replay(db, 'version', 'owner')
    assert len(calls) == 5
