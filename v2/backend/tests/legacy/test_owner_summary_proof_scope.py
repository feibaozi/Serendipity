"""Call-scope cache boundaries; the immutable summary validator is stubbed here.

Full journal/paid-source validation remains covered by the normal source tests
and the separate offline original-history profile, not by these unit stubs.
"""
from collections import Counter
from contextlib import closing
import sqlite3

import pytest

from app.research_lab import team_dispatch_summary as summary


@pytest.fixture
def db():
    with closing(sqlite3.connect(':memory:')) as connection:
        connection.execute('CREATE TABLE changes (value INTEGER)')
        connection.commit()
        yield connection


def test_diamond_uses_one_complete_proof_and_defensive_copies(db, monkeypatch):
    calls = Counter()

    def validate(connection, version, receipt, *, applying=False):
        calls[receipt] += 1
        if receipt == 'root':
            first = summary.require_owner_summary(connection, version, 'child')
            first['event']['value'] = 'caller mutation'
            second = summary.require_owner_summary(connection, version, 'child')
            assert second['event']['value'] == 'original'
        return dict(binding=receipt, event=dict(value='original'))

    monkeypatch.setattr(summary, '_require_owner_summary', validate)
    assert summary.require_owner_summary(db, 'version', 'root')['binding'] == 'root'
    assert calls == dict(root=1, child=1)
    assert not db.in_transaction


def test_exiting_call_and_starting_new_transaction_do_not_reuse(db, monkeypatch):
    calls = []
    monkeypatch.setattr(summary, '_require_owner_summary',
        lambda *args, **kwargs: calls.append(1) or dict(binding='same'))
    db.execute('BEGIN')
    summary.require_owner_summary(db, 'version', 'same')
    summary.require_owner_summary(db, 'version', 'same')
    assert db.in_transaction  # Caller still owns its transaction.
    db.rollback()
    db.execute('BEGIN')
    summary.require_owner_summary(db, 'version', 'same')
    assert len(calls) == 3


def test_another_database_never_inherits_same_receipt(db, monkeypatch):
    calls = []
    with closing(sqlite3.connect(':memory:')) as other:
        def validate(connection, version, receipt, *, applying=False):
            calls.append(connection)
            if connection is db:
                result = summary.require_owner_summary(other, version, receipt)
                assert result['origin'] == 'other'
            return dict(origin='first' if connection is db else 'other')

        monkeypatch.setattr(summary, '_require_owner_summary', validate)
        assert summary.require_owner_summary(db, 'version', 'same')['origin'] == 'first'
    assert calls == [db, other]


def test_mutation_discards_cached_proof_and_aborts_mixed_snapshot(db, monkeypatch):
    child_calls = []

    def validate(connection, version, receipt, *, applying=False):
        if receipt == 'root':
            summary.require_owner_summary(connection, version, 'child')
            connection.execute('INSERT INTO changes VALUES (1)')
            summary.require_owner_summary(connection, version, 'child')
        else:
            child_calls.append(connection.execute('SELECT COUNT(*) FROM changes').fetchone()[0])
        return dict(binding=receipt)

    monkeypatch.setattr(summary, '_require_owner_summary', validate)
    db.execute('BEGIN')
    with pytest.raises(ValueError, match='changed during'):
        summary.require_owner_summary(db, 'version', 'root')
    assert child_calls == [0, 1]
    assert db.in_transaction  # No rollback of a transaction owned by the caller.
    summary.require_owner_summary(db, 'version', 'child')
    assert child_calls == [0, 1, 1]


def test_failed_complete_proof_is_not_cached(db, monkeypatch):
    attempts = 0

    def validate(connection, version, receipt, *, applying=False):
        nonlocal attempts
        if receipt == 'root':
            with pytest.raises(ValueError, match='invalid original'):
                summary.require_owner_summary(connection, version, 'child')
            return summary.require_owner_summary(connection, version, 'child')
        attempts += 1
        if attempts == 1:
            raise ValueError('invalid original')
        return dict(binding=receipt)

    monkeypatch.setattr(summary, '_require_owner_summary', validate)
    assert summary.require_owner_summary(db, 'version', 'root') == dict(binding='child')
    assert attempts == 2


def test_applying_proof_neither_uses_nor_populates_complete_cache(db, monkeypatch):
    calls = []

    def validate(connection, version, receipt, *, applying=False):
        calls.append((receipt, applying))
        if receipt == 'root':
            summary.require_owner_summary(connection, version, 'child', applying=True)
            summary.require_owner_summary(connection, version, 'child')
            summary.require_owner_summary(connection, version, 'child', applying=True)
            summary.require_owner_summary(connection, version, 'child')
        return dict(binding=receipt, applying=applying)

    monkeypatch.setattr(summary, '_require_owner_summary', validate)
    summary.require_owner_summary(db, 'version', 'root')
    assert calls == [('root', False), ('child', True), ('child', False), ('child', True)]


def test_cycle_is_rejected_and_context_is_reset(db, monkeypatch):
    def cyclic(connection, version, receipt, *, applying=False):
        return summary.require_owner_summary(connection, version, receipt)

    monkeypatch.setattr(summary, '_require_owner_summary', cyclic)
    with pytest.raises(ValueError, match='cyclic'):
        summary.require_owner_summary(db, 'version', 'same')
    monkeypatch.setattr(summary, '_require_owner_summary', lambda *args, **kwargs: dict(binding='same'))
    assert summary.require_owner_summary(db, 'version', 'same') == dict(binding='same')


def test_changed_review_never_reuses_another_review_proof(db, monkeypatch):
    calls = []

    def validate(connection, version, receipt, *, applying=False):
        calls.append((version, receipt))
        if receipt == 'root':
            assert summary.require_owner_summary(connection, 'first', 'child')['version'] == 'first'
            assert summary.require_owner_summary(connection, 'second', 'child')['version'] == 'second'
        return dict(version=version)

    monkeypatch.setattr(summary, '_require_owner_summary', validate)
    summary.require_owner_summary(db, 'first', 'root')
    assert calls == [('first', 'root'), ('first', 'child'), ('second', 'child')]


@pytest.mark.parametrize('end_snapshot', ['commit', 'rollback'])
def test_ending_and_replacing_snapshot_inside_call_cannot_reuse_cache(db, monkeypatch, end_snapshot):
    def validate(connection, version, receipt, *, applying=False):
        if receipt == 'root':
            summary.require_owner_summary(connection, version, 'child')
            getattr(connection, end_snapshot)()
            connection.execute('BEGIN')
            summary.require_owner_summary(connection, version, 'child')
        return dict(binding=receipt)

    monkeypatch.setattr(summary, '_require_owner_summary', validate)
    db.execute('BEGIN')
    with pytest.raises(ValueError, match='snapshot changed'):
        summary.require_owner_summary(db, 'version', 'root')
