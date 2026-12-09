"""Cache boundaries only; full original-source checks use the isolated A probe."""
from copy import deepcopy
import json
import sqlite3

import pytest

from app.research_lab import team_dispatch_summary as summary, team_owner_work as owner

from app.research_lab import specialist_rounds, team_primary_repair as primary


@pytest.fixture
def source(tmp_path, monkeypatch):
    path = tmp_path / 'journal.sqlite'
    with sqlite3.connect(path) as db:
        db.execute('create table evidence (value text)')
        db.execute('insert into evidence values (?)', (json.dumps({'refs': ['original']}),))
    calls = []

    def prove(db, version, evidence, *, current):
        calls.append(current)
        expected = json.loads(db.execute('select value from evidence').fetchone()[0])
        if version != 'v' or evidence != expected:
            raise ValueError('changed exact frozen evidence')
        return deepcopy(expected)

    monkeypatch.setattr(primary, '_require_base', prove)
    return path, calls


def test_historical_success_reuses_only_same_snapshot_and_detaches_values(source):
    path, calls = source
    evidence = {'refs': ['original']}
    with specialist_rounds.read_snapshot(path) as db, summary.proof_scope(db):
        first = primary.require_base(db, 'v', evidence, current=False)
        first['refs'].append('caller mutation')
        assert primary.require_base(db, 'v', evidence, current=False) == evidence
        assert calls == [False]
        for _ in range(2):
            primary.require_base(db, 'v', evidence, current=True)
        assert calls == [False, True, True]
        changed = {'refs': ['forged']}
        for _ in range(2):
            with pytest.raises(ValueError, match='frozen evidence'):
                primary.require_base(db, 'v', changed, current=False)
        assert calls[-2:] == [False, False]
    with specialist_rounds.read_snapshot(path) as db, summary.proof_scope(db):
        primary.require_base(db, 'v', evidence, current=False)
    assert len(calls) == 6


def test_new_snapshot_rechecks_persisted_tampering_and_plain_connection_never_reuses(source):
    path, calls = source
    evidence = {'refs': ['original']}
    with specialist_rounds.read_snapshot(path) as db, summary.proof_scope(db):
        primary.require_base(db, 'v', evidence, current=False)
    with sqlite3.connect(path) as db:
        db.execute('update evidence set value=?', (json.dumps({'refs': ['changed source']}),))
    with specialist_rounds.read_snapshot(path) as db, summary.proof_scope(db):
        with pytest.raises(ValueError, match='frozen evidence'):
            primary.require_base(db, 'v', evidence, current=False)
    with sqlite3.connect(path) as db:
        for _ in range(2):
            with pytest.raises(ValueError, match='frozen evidence'):
                primary.require_base(db, 'v', evidence, current=False)
    assert len(calls) == 4


def test_connection_changes_invalidate_a_prior_historical_success(source):
    path, calls = source
    with sqlite3.connect(path, factory=specialist_rounds._ReadSnapshot) as db:
        db.proofs = {}
        db.execute('BEGIN')
        with summary.proof_scope(db):
            primary.require_base(db, 'v', {'refs': ['original']}, current=False)
            db.execute('update evidence set value=?', (json.dumps({'refs': ['changed source']}),))
            with pytest.raises(ValueError, match='frozen evidence'):
                primary.require_base(db, 'v', {'refs': ['original']}, current=False)
    assert calls == [False, False]


def test_plain_connection_shares_only_its_existing_operation_and_rechecks_current(source):
    path, calls = source
    evidence = {'refs': ['original']}
    with sqlite3.connect(path) as db:
        db.execute('BEGIN')
        with summary.proof_scope(db):
            for _ in range(2):
                primary.require_base(db, 'v', evidence, current=False)
            for _ in range(2):
                primary.require_base(db, 'v', evidence, current=True)
        assert calls == [False, True, True]
        with summary.proof_scope(db):
            primary.require_base(db, 'v', evidence, current=False)
        assert calls == [False, True, True, False]


@pytest.mark.parametrize('break_scope', ['commit', 'rollback', 'savepoint'])
def test_transaction_identity_damage_is_rejected(source, monkeypatch, break_scope):
    path, _ = source
    original = primary._require_base

    def changed(db, *args, **kwargs):
        result = original(db, *args, **kwargs)
        if break_scope == 'savepoint':
            db.execute('RELEASE SAVEPOINT ' + summary._summary_proof_call.get()['savepoint'])
        else:
            getattr(db, break_scope)()
            db.execute('BEGIN')
        return result

    monkeypatch.setattr(primary, '_require_base', changed)
    with sqlite3.connect(path) as db:
        db.execute('BEGIN')
        with pytest.raises(ValueError, match='snapshot changed'):
            with summary.proof_scope(db) as scope:
                primary.require_base(db, 'v', {'refs': ['original']}, current=False)
        assert scope['memo'] == {}
