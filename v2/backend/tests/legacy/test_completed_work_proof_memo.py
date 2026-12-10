"""Only immutable work provenance is reused, current material checks always run."""
from contextlib import closing
from copy import deepcopy
import sqlite3

import pytest

from app.api import research_role_transport as transport
from app.research_lab import specialist_rounds, team_peer_update_review


def setup(monkeypatch):
    record = {'work': {'work_id': 'work'}, 'sent': {'event': {'role': 'data'}}}
    calls = []
    monkeypatch.setattr(team_peer_update_review, 'work_record', lambda *a: deepcopy(record))
    monkeypatch.setattr(team_peer_update_review, 'work_scope', lambda *a: {'materials': {'dataset': 'current'}})
    monkeypatch.setattr(transport, '_peer_update_work_history', lambda *a, **kw: calls.append('history'))
    monkeypatch.setattr(transport, '_require_tool_scope', lambda *a, **kw: calls.append('current'))
    return record, calls


def invoke(db, **kwargs):
    return transport._peer_update_work_proof(db, 'root', 'project', 'version', 'chain', 'task', 'work', **kwargs)


def test_owned_snapshot_reuses_history_but_rechecks_current_and_detects_cycle(monkeypatch):
    record, calls = setup(monkeypatch)
    with closing(sqlite3.connect(':memory:', factory=specialist_rounds._ReadSnapshot)) as db:
        db.proofs = {}
        db.execute('PRAGMA query_only=ON')
        db.execute('BEGIN')
        invoke(db)
        invoke(db)
        assert calls == ['history', 'current', 'current']
        with pytest.raises(ValueError, match='cyclic'):
            invoke(db, visiting={('completed_work', 'task', 'work')})
        record['work']['work_id'] = 'changed'
        invoke(db)
        assert calls[-2:] == ['history', 'current']
        monkeypatch.setattr(transport, '_require_tool_scope', lambda *a, **kw: (_ for _ in ()).throw(ValueError('revoked')))
        with pytest.raises(ValueError, match='revoked'):
            invoke(db)


def test_history_failure_is_not_cached_and_plain_dict_cannot_enable_reuse(monkeypatch):
    _, calls = setup(monkeypatch)
    with closing(sqlite3.connect(':memory:', factory=specialist_rounds._ReadSnapshot)) as db:
        db.proofs = {}
        db.execute('PRAGMA query_only=ON')
        db.execute('BEGIN')
        def fail(*a, **kw):
            calls.append('failed')
            raise ValueError('unknown original transport')
        monkeypatch.setattr(transport, '_peer_update_work_history', fail)
        for _ in range(2):
            with pytest.raises(ValueError, match='unknown'):
                invoke(db)
        assert calls == ['failed', 'failed']
    _, calls = setup(monkeypatch)
    with closing(sqlite3.connect(':memory:')) as db:
        db.execute('BEGIN')
        memo = {}
        invoke(db, owner_memo=memo)
        invoke(db, owner_memo=memo)
        assert calls == ['history', 'current', 'history', 'current']


def test_write_scope_invalidates_history_after_write(monkeypatch):
    _, calls = setup(monkeypatch)
    with closing(sqlite3.connect(':memory:')) as db:
        db.execute('CREATE TABLE changes(value)')
        db.execute('BEGIN')
        with transport.team_dispatch_summary.proof_scope(db):
            invoke(db)
            invoke(db)
            db.execute('INSERT INTO changes VALUES (1)')
            invoke(db)
        assert calls == ['history', 'current', 'current', 'history', 'current']
