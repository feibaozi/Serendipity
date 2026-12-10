"""Reuse between complete historical proofs in one caller-owned write scope."""
from contextlib import closing
import sqlite3

import pytest

from app.research_lab import team_dispatch_summary as summary


@pytest.fixture
def writing():
    with closing(sqlite3.connect(':memory:')) as db:
        db.execute('CREATE TABLE sample (value INTEGER)')
        db.execute('BEGIN IMMEDIATE')
        yield db


def test_shared_write_scope_reuses_until_actual_write_and_clears_at_exit(writing, monkeypatch):
    calls = []
    def validate(db, version, receipt, *, applying=False):
        calls.append(db.execute('SELECT COUNT(*) FROM sample').fetchone()[0])
        return dict(binding=receipt, event=dict(values=['original']))
    monkeypatch.setattr(summary, '_require_owner_summary', validate)
    with summary.proof_scope(writing):
        first = summary.require_owner_summary(writing, 'v', 's')
        first['event']['values'].append('caller change')
        assert summary.require_owner_summary(writing, 'v', 's')['event']['values'] == ['original']
        assert calls == [0]
        writing.execute('INSERT INTO sample VALUES (1)')
        summary.require_owner_summary(writing, 'v', 's')
        summary.require_owner_summary(writing, 'v', 's')
        assert calls == [0, 1]
    assert writing.in_transaction
    summary.require_owner_summary(writing, 'v', 's')
    assert calls == [0, 1, 1]


def test_applying_and_failed_complete_proofs_are_not_shared(writing, monkeypatch):
    calls = []
    def validate(db, version, receipt, *, applying=False):
        calls.append((receipt, applying))
        if receipt == 'failed':
            raise ValueError('not fully verified')
        return dict(binding=receipt)
    monkeypatch.setattr(summary, '_require_owner_summary', validate)
    with summary.proof_scope(writing):
        for applying in (True, False, True, False):
            summary.require_owner_summary(writing, 'v', 's', applying=applying)
        for _ in range(2):
            with pytest.raises(ValueError, match='not fully verified'):
                summary.require_owner_summary(writing, 'v', 'failed')
    assert calls == [('s', True), ('s', False), ('s', True), ('failed', False), ('failed', False)]


@pytest.mark.parametrize('ending', ['commit', 'rollback'])
def test_write_scope_rejects_replaced_transaction(writing, monkeypatch, ending):
    monkeypatch.setattr(summary, '_require_owner_summary', lambda *args, **kwargs: dict(binding='s'))
    with pytest.raises(ValueError, match='snapshot changed'):
        with summary.proof_scope(writing):
            summary.require_owner_summary(writing, 'v', 's')
            getattr(writing, ending)()
            writing.execute('BEGIN')
            summary.require_owner_summary(writing, 'v', 's')
    assert summary._summary_proof_call.get() is None


def test_scope_failure_preserves_callers_write_and_original_error(writing, monkeypatch):
    monkeypatch.setattr(summary, '_require_owner_summary', lambda *args, **kwargs: dict(binding='s'))
    with pytest.raises(RuntimeError, match='original error'):
        with summary.proof_scope(writing):
            summary.require_owner_summary(writing, 'v', 's')
            writing.execute('INSERT INTO sample VALUES (1)')
            raise RuntimeError('original error')
    assert writing.in_transaction
    assert writing.execute('SELECT COUNT(*) FROM sample').fetchone()[0] == 1
    assert summary._summary_proof_call.get() is None


def test_scope_requires_existing_transaction():
    with closing(sqlite3.connect(':memory:')) as db:
        with pytest.raises(ValueError, match='existing transaction'):
            with summary.proof_scope(db):
                pass
