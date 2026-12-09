"""Completed-history proof reuse stays within an owned, unchanged view."""
import sqlite3

from app.api import research_role_transport as transport
from app.research_lab import specialist_rounds, team_dispatch_summary


def test_paid_completion_reuse_is_exact_and_write_invalidated(tmp_path, monkeypatch):
    path = tmp_path / 'journal.sqlite'
    with sqlite3.connect(path) as db:
        db.execute('CREATE TABLE changes(value)')
    calls = []
    monkeypatch.setattr(transport, '_verify_owner_work_completion_uncached',
                        lambda *args, **kwargs: calls.append(args[-1]))
    def verify(db, receipt):
        transport._verify_owner_work_completion(db, tmp_path, 'project', 'version', 'chain', receipt)
    with specialist_rounds.read_snapshot(path) as db:
        verify(db, dict(binding='first'))
        verify(db, dict(binding='first'))
        verify(db, dict(binding='different'))
    assert len(calls) == 2
    with sqlite3.connect(path) as db:
        db.execute('BEGIN IMMEDIATE')
        with team_dispatch_summary.proof_scope(db):
            verify(db, dict(binding='first'))
            verify(db, dict(binding='first'))
            assert len(calls) == 3
            db.execute('INSERT INTO changes VALUES (1)')
            verify(db, dict(binding='first'))
            assert len(calls) == 4
    with sqlite3.connect(path) as db:
        verify(db, dict(binding='first'))
        verify(db, dict(binding='first'))
    assert len(calls) == 6
