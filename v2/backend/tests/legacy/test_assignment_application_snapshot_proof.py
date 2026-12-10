"""Snapshot reuse boundaries; actual old assignment proofs are checked separately."""
from copy import deepcopy
import json
import sqlite3

import pytest

from app.research_lab import team_dispatch_summary as summary, team_owner_work as owner

from app.research_lab import specialist_rounds, team_work_assignment as assignment


@pytest.fixture
def source(tmp_path, monkeypatch):
    path = tmp_path / 'journal.sqlite'
    receipt = dict(owner_work_id='owner', step_binding='step', result_binding='result',
                   value=dict(tasks=[dict(goal='original goal')]), application=dict(kind='assign_work', binding='application'))
    row = dict(binding='application', event=dict(items=['original workspace item']))
    with sqlite3.connect(path) as db:
        db.execute('create table frozen (receipt text, row_value text)')
        db.execute('insert into frozen values (?, ?)', (json.dumps(receipt), json.dumps(row)))
    calls = []

    def prove(db, version, actual, binding):
        calls.append((version, binding))
        expected, saved = map(json.loads, db.execute('select receipt,row_value from frozen').fetchone())
        if version != 'v' or binding != saved['binding'] or actual != expected:
            raise ValueError('changed complete assignment receipt or application')
        return saved

    monkeypatch.setattr(assignment, '_require_application', prove)
    monkeypatch.setattr(owner, 'require_result', lambda *args: deepcopy(receipt))
    return path, receipt, row, calls


def test_same_snapshot_reuses_success_and_preserves_detached_receipt_and_row(source):
    path, receipt, row, calls = source
    with specialist_rounds.read_snapshot(path) as db, summary.proof_scope(db):
        result = assignment.require_application(db, 'v', receipt, 'application')
        result['event']['items'].append('caller mutation')
        assert assignment.require_application(db, 'v', receipt, 'application') == row
        assert len(calls) == 1
        changed = deepcopy(receipt)
        changed['value']['tasks'][0]['goal'] = 'forged goal'
        for _ in range(2):
            with pytest.raises(ValueError, match='complete assignment'):
                assignment.require_application(db, 'v', changed, 'application')
        assert len(calls) == 3
        assert assignment.require_application(db, 'v', receipt, 'application') == row
    with specialist_rounds.read_snapshot(path) as db, summary.proof_scope(db):
        assignment.require_application(db, 'v', receipt, 'application')
    assert len(calls) == 4


def test_next_snapshot_rechecks_changed_source_and_plain_connections_never_cache(source):
    path, receipt, _, calls = source
    with specialist_rounds.read_snapshot(path) as db, summary.proof_scope(db):
        assignment.require_application(db, 'v', receipt, 'application')
    with sqlite3.connect(path) as db:
        db.execute('update frozen set receipt=?', (json.dumps({'tampered': True}),))
    with specialist_rounds.read_snapshot(path) as db, summary.proof_scope(db):
        with pytest.raises(ValueError, match='complete assignment'):
            assignment.require_application(db, 'v', receipt, 'application')
    with sqlite3.connect(path, factory=specialist_rounds._ReadSnapshot) as db:
        db.proofs = {}
        db.execute('BEGIN')
        for _ in range(2):
            with pytest.raises(ValueError, match='complete assignment'):
                assignment.require_application(db, 'v', receipt, 'application')
        assert not db.proofs  # A writable connection cannot impersonate an owned read view.
    assert len(calls) == 4


def test_cached_history_never_admits_new_apply_and_current_permission_is_rechecked(source, monkeypatch):
    path, receipt, _, _ = source
    admission = dict(permission='original permission')
    checked = []

    def current_owner(db, version, actual, *, current):
        checked.append((current, admission['permission']))
        assert actual == receipt
        raise PermissionError(admission['permission'])

    monkeypatch.setattr(assignment, '_owner', current_owner)
    monkeypatch.setattr(assignment.team, '_history', lambda *args: [])
    with specialist_rounds.read_snapshot(path) as db, summary.proof_scope(db):
        assignment.require_application(db, 'v', receipt, 'application')
        for permission in ('original permission', 'permission withdrawn in metadata'):
            admission['permission'] = permission
            with pytest.raises(PermissionError, match=permission):
                assignment.apply(db, 'v', receipt)
    assert checked == [(True, 'original permission'), (True, 'permission withdrawn in metadata')]


def test_plain_connection_reuses_only_same_scope_and_invalidates_after_write(source):
    path, receipt, row, calls = source
    with sqlite3.connect(path) as db:
        db.execute('BEGIN')
        with summary.proof_scope(db):
            for _ in range(2):
                assert assignment.require_application(db, 'v', receipt, 'application') == row
            assert len(calls) == 1
            changed = dict(row, event=dict(items=['new journal fact']))
            db.execute('update frozen set row_value=?', (json.dumps(changed),))
            assert assignment.require_application(db, 'v', receipt, 'application') == changed
            assert len(calls) == 2
        with summary.proof_scope(db):
            assert assignment.require_application(db, 'v', receipt, 'application') == changed
        assert len(calls) == 3


def test_actual_applying_result_is_never_cached_even_if_receipt_claims_complete(source, monkeypatch):
    path, receipt, row, calls = source
    monkeypatch.setattr(owner, 'require_result', lambda *args: dict(receipt, application=None))
    with sqlite3.connect(path) as db:
        db.execute('BEGIN')
        with summary.proof_scope(db) as scope:
            for _ in range(2):
                assert assignment.require_application(db, 'v', receipt, 'application') == row
            assert len(calls) == 2
            assert not any(key[0] == 'owner_assignment_application' for key in scope['memo'])


@pytest.mark.parametrize('break_scope', ['commit', 'rollback', 'savepoint'])
def test_assignment_transaction_identity_damage_is_rejected(source, monkeypatch, break_scope):
    path, receipt, _, _ = source
    original = assignment._require_application

    def changed(db, *args):
        result = original(db, *args)
        if break_scope == 'savepoint':
            db.execute('RELEASE SAVEPOINT ' + summary._summary_proof_call.get()['savepoint'])
        else:
            getattr(db, break_scope)()
            db.execute('BEGIN')
        return result

    monkeypatch.setattr(assignment, '_require_application', changed)
    with sqlite3.connect(path) as db:
        db.execute('BEGIN')
        with pytest.raises(ValueError, match='snapshot changed'):
            with summary.proof_scope(db) as scope:
                assignment.require_application(db, 'v', receipt, 'application')
        assert scope['memo'] == {}
