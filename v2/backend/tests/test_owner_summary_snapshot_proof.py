"""Owned query-only view reuse; the complete validator is stubbed in scope tests."""
from contextlib import closing
import sqlite3

import pytest

from app.research_lab import specialist_rounds, team_dispatch_summary as summary


@pytest.fixture
def journal(tmp_path):
    path = tmp_path / 'journal.sqlite'
    with closing(sqlite3.connect(path)) as db:
        db.execute('CREATE TABLE example (value INTEGER)')
    return path


def test_same_owned_snapshot_reuses_success_and_returns_independent_values(journal, monkeypatch):
    calls = []
    def validate(*args, **kwargs):
        calls.append(1)
        return dict(binding='same', event=dict(value=['original']))
    monkeypatch.setattr(summary, '_require_owner_summary', validate)
    with specialist_rounds.read_snapshot(journal) as db:
        value = summary.require_owner_summary(db, 'version', 'same')
        value['event']['value'].append('caller mutation')
        assert summary.require_owner_summary(db, 'version', 'same')['event']['value'] == ['original']
        assert len(calls) == 1
    assert db.proofs == {}
    with specialist_rounds.read_snapshot(journal) as other:
        summary.require_owner_summary(other, 'version', 'same')
    assert len(calls) == 2


def test_applying_never_reads_or_populates_snapshot_complete_cache(journal, monkeypatch):
    calls = []
    def validate(*args, applying=False):
        calls.append(applying)
        return dict(binding='same', applying=applying)
    monkeypatch.setattr(summary, '_require_owner_summary', validate)
    with specialist_rounds.read_snapshot(journal) as db:
        summary.require_owner_summary(db, 'v', 'same', applying=True)
        summary.require_owner_summary(db, 'v', 'same')
        summary.require_owner_summary(db, 'v', 'same', applying=True)
        summary.require_owner_summary(db, 'v', 'same')
    assert calls == [True, False, True]


def test_failed_validation_is_not_cached_in_snapshot(journal, monkeypatch):
    calls = []
    def validate(*args, **kwargs):
        calls.append(1)
        if len(calls) == 1:
            raise ValueError('exact historical validation failed')
        return dict(binding='same')
    monkeypatch.setattr(summary, '_require_owner_summary', validate)
    with specialist_rounds.read_snapshot(journal) as db:
        with pytest.raises(ValueError, match='historical'):
            summary.require_owner_summary(db, 'v', 'same')
        assert summary.require_owner_summary(db, 'v', 'same') == dict(binding='same')
        assert summary.require_owner_summary(db, 'v', 'same') == dict(binding='same')
    assert len(calls) == 2


def test_ordinary_write_connection_does_not_get_view_cache(journal, monkeypatch):
    calls = []
    monkeypatch.setattr(summary, '_require_owner_summary', lambda *args, **kwargs: calls.append(1) or dict(binding='same'))
    with closing(sqlite3.connect(journal)) as db:
        db.execute('BEGIN')
        summary.require_owner_summary(db, 'v', 'same')
        summary.require_owner_summary(db, 'v', 'same')
        assert db.in_transaction
    assert len(calls) == 2


def test_changed_review_receipt_and_query_only_toggle_do_not_share_proof(journal, monkeypatch):
    calls = []
    monkeypatch.setattr(summary, '_require_owner_summary', lambda *args, **kwargs: calls.append(args[1:]) or dict(binding=args[2]))
    with specialist_rounds.read_snapshot(journal) as db:
        summary.require_owner_summary(db, 'v', 'same')
        summary.require_owner_summary(db, 'other', 'same')
        summary.require_owner_summary(db, 'v', 'different')
        db.execute('PRAGMA query_only=OFF')
        db.execute('INSERT INTO example VALUES (1)')
        db.execute('PRAGMA query_only=ON')
        summary.require_owner_summary(db, 'v', 'same')
    assert len(calls) == 4
