"""An applied historical receipt can be reused only in an owned proof view."""
from contextlib import closing
from copy import deepcopy
import sqlite3

import pytest

from app.api import research_role_transport as transport
from app.research_lab import specialist_rounds, team_owner_work as owner


def prepared(monkeypatch, *, applied=True):
    packet = dict(owner_work_id='owner', binding='step', context_binding='context')
    receipt = dict(owner_work_id='owner', step_binding='step', context_binding='context',
                   producer={'slot': 'owner_work'}, result_binding='result', output_kind='task_progress',
                   value={'note': 'original'}, application={'kind': 'task_progress'} if applied else None)
    known = dict(packet=packet, status='accepted', raw={'note': 'original'}, producer=receipt['producer'],
                 result_binding='result', safe_errors=None)
    calls = []
    def prove(*args, **kwargs):
        calls.append('known')
        return deepcopy(known)
    monkeypatch.setattr(transport, '_owner_known_step_paid', prove)
    monkeypatch.setattr(owner, 'require_result', lambda *a: deepcopy(receipt))
    monkeypatch.setattr(owner, '_parse', lambda *a: ('task_progress', {'note': 'original'}))
    return calls


def invoke(db, root='root', **kwargs):
    return transport._owner_step_paid(db, root, 'project', 'version', 'chain', 'owner', 'step', **kwargs)


def test_snapshot_history_reuse_returns_independent_values_and_checks_cycle(monkeypatch):
    calls = prepared(monkeypatch)
    with closing(sqlite3.connect(':memory:', factory=specialist_rounds._ReadSnapshot)) as db:
        db.proofs = {}
        db.execute('PRAGMA query_only=ON')
        db.execute('BEGIN')
        packet, receipt = invoke(db)
        packet['binding'] = 'corrupt'
        receipt['value']['note'] = 'corrupt'
        again = invoke(db)
        assert again[0]['binding'] == 'step'
        assert again[1]['value'] == {'note': 'original'}
        assert calls == ['known']
        with pytest.raises(ValueError, match='cyclic'):
            invoke(db, visiting={('owner_step', 'owner', 'step')})
        invoke(db, root='other-root')
        assert calls == ['known', 'known']
    with closing(sqlite3.connect(':memory:', factory=specialist_rounds._ReadSnapshot)) as other:
        other.proofs = {}
        other.execute('PRAGMA query_only=ON')
        other.execute('BEGIN')
        invoke(other)
        assert len(calls) == 3


def test_write_scope_invalidates_and_plain_dict_cannot_activate_reuse(monkeypatch):
    calls = prepared(monkeypatch)
    with closing(sqlite3.connect(':memory:')) as db:
        db.execute('CREATE TABLE changes(value)')
        db.execute('BEGIN')
        memo = {}
        invoke(db, owner_memo=memo)
        invoke(db, owner_memo=memo)
        assert len(calls) == 2
        with transport.team_dispatch_summary.proof_scope(db):
            invoke(db)
            invoke(db)
            assert len(calls) == 3
            db.execute('INSERT INTO changes VALUES (1)')
            invoke(db)
            assert len(calls) == 4


def test_unapplied_or_failed_proof_does_not_publish_success(monkeypatch):
    calls = prepared(monkeypatch, applied=False)
    with closing(sqlite3.connect(':memory:', factory=specialist_rounds._ReadSnapshot)) as db:
        db.proofs = {}
        db.execute('PRAGMA query_only=ON')
        db.execute('BEGIN')
        invoke(db)
        invoke(db)
        assert len(calls) == 2
        def unknown(*a, **kw):
            calls.append('unknown')
            raise ValueError('original transport unknown')
        monkeypatch.setattr(transport, '_owner_known_step_paid', unknown)
        for _ in range(2):
            with pytest.raises(ValueError, match='unknown'):
                invoke(db)
        assert calls[-2:] == ['unknown', 'unknown']
