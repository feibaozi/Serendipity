"""Issued historical facts may be reused inside one existing write-proof scope."""
from contextlib import closing
from copy import deepcopy
import sqlite3

import pytest

from app.research_lab import team_dispatch_summary as summary


@pytest.fixture
def setup(monkeypatch):
    calls = []
    def history(db, subject):
        value = db.execute('SELECT count(*) FROM changes').fetchone()[0]
        return [dict(binding='issued', event=dict(evidence={'value': value}, eligible=True))]
    def prove(db, version, row):
        calls.append((db, version))
        return deepcopy(row)
    monkeypatch.setattr(summary.specialist_rounds, 'history', history)
    monkeypatch.setattr(summary, '_issued_proof', prove)
    return calls


@pytest.fixture
def db():
    with closing(sqlite3.connect(':memory:')) as connection:
        connection.execute('CREATE TABLE changes (value INTEGER)')
        connection.execute('BEGIN')
        yield connection


def test_same_write_scope_reuses_only_success_and_returns_copies(db, setup):
    with summary.proof_scope(db):
        first = summary.require_issued(db, 'v', 'issued')
        first['event']['evidence']['value'] = 'mutated'
        assert summary.require_issued(db, 'v', 'issued')['event']['evidence']['value'] == 0
    assert len(setup) == 1 and db.in_transaction


def test_write_invalidates_history_before_next_proof(db, setup):
    with summary.proof_scope(db):
        summary.require_issued(db, 'v', 'issued')
        db.execute('INSERT INTO changes VALUES (1)')
        assert summary.require_issued(db, 'v', 'issued')['event']['evidence']['value'] == 1
    assert len(setup) == 2


def test_write_during_historical_validation_cannot_populate_cache(db, setup, monkeypatch):
    original = summary._issued_proof
    def mixed(connection, *args):
        row = original(connection, *args)
        connection.execute('INSERT INTO changes VALUES (1)')
        return row
    monkeypatch.setattr(summary, '_issued_proof', mixed)
    with summary.proof_scope(db):
        with pytest.raises(ValueError, match='snapshot changed during'):
            summary.require_issued(db, 'v', 'issued')
        monkeypatch.setattr(summary, '_issued_proof', original)
        assert summary.require_issued(db, 'v', 'issued')['event']['evidence']['value'] == 1
    assert len(setup) == 2


def test_current_readiness_is_rechecked_on_a_historical_cache_hit(db, setup, monkeypatch):
    checks = []
    actual = dict(evidence={'value': 0}, eligible=True)
    monkeypatch.setattr(summary, 'facts', lambda *args: checks.append(1) or deepcopy(actual))
    with summary.proof_scope(db):
        summary.require_issued(db, 'v', 'issued', current=True)
        actual['eligible'] = False
        with pytest.raises(ValueError, match='no longer current'):
            summary.require_issued(db, 'v', 'issued', current=True)
    assert len(setup) == 1 and len(checks) == 2


def test_failed_historical_proof_is_never_cached(db, setup, monkeypatch):
    original = summary._issued_proof
    attempts = []
    def fail_once(*args):
        attempts.append(1)
        if len(attempts) == 1:
            raise ValueError('invalid historical issued record')
        return original(*args)
    monkeypatch.setattr(summary, '_issued_proof', fail_once)
    with summary.proof_scope(db):
        with pytest.raises(ValueError, match='invalid historical'):
            summary.require_issued(db, 'v', 'issued')
        summary.require_issued(db, 'v', 'issued')
        summary.require_issued(db, 'v', 'issued')
    assert len(attempts) == 2


@pytest.mark.parametrize('end', ['commit', 'rollback'])
def test_replaced_transaction_cannot_complete_its_old_proof_scope(db, setup, end):
    with pytest.raises(ValueError, match='snapshot changed'):
        with summary.proof_scope(db):
            summary.require_issued(db, 'v', 'issued')
            getattr(db, end)()
            db.execute('BEGIN')
            summary.require_issued(db, 'v', 'issued')
    with summary.proof_scope(db):
        summary.require_issued(db, 'v', 'issued')
    assert len(setup) >= 2


def test_separate_scopes_reviews_and_databases_do_not_share(db, setup):
    with summary.proof_scope(db):
        summary.require_issued(db, 'v', 'issued')
        summary.require_issued(db, 'other-review', 'issued')
        with closing(sqlite3.connect(':memory:')) as other:
            other.execute('CREATE TABLE changes (value INTEGER)')
            other.execute('BEGIN')
            with summary.proof_scope(other):
                summary.require_issued(other, 'v', 'issued')
                summary.require_issued(other, 'v', 'issued')
        summary.require_issued(db, 'v', 'issued')
    with summary.proof_scope(db):
        summary.require_issued(db, 'v', 'issued')
    assert len(setup) == 4
