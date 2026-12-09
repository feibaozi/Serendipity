"""Read preparation must be rejected if journal bytes change before the write lock."""
from contextlib import contextmanager
import sqlite3

import pytest

from app.api import research_team_actions as actions, research_role_transport as transport
from app.research_lab import specialist_rounds


@pytest.mark.parametrize('changed', [False, True])
@pytest.mark.parametrize('pending_context', [False, True])
def test_current_rechecks_exact_journal_bytes_after_snapshot(tmp_path, monkeypatch, changed, pending_context):
    path = tmp_path / 'review.sqlite'
    with sqlite3.connect(path) as db:
        specialist_rounds.initialize(db)
        db.execute('INSERT INTO specialist_rounds VALUES (?,?,?,?)', ('subject', 0, 'binding', 'original'))
    saved = dict(state='summarized', receipt='receipt',
                 evidence=dict(question='question', materials=dict(_question='question')))
    monkeypatch.setattr(actions, 'context', lambda *args: ('question', {}, 'version', path))
    original_snapshot = specialist_rounds.read_snapshot

    @contextmanager
    def snapshot_then_change(actual_path):
        with original_snapshot(actual_path) as db:
            yield db
        if changed:
            with sqlite3.connect(path) as writer:
                writer.execute("UPDATE specialist_rounds SET body='changed'")

    monkeypatch.setattr(specialist_rounds, 'read_snapshot', snapshot_then_change)
    def status(db, version):
        assert isinstance(db, specialist_rounds._ReadSnapshot)
        assert db.execute('PRAGMA query_only').fetchone()[0] == 1
        return saved
    monkeypatch.setattr(actions.team_dispatch_summary, 'status', status)
    monkeypatch.setattr(actions.team_dispatch_summary, '_saved', lambda *args: dict(binding='receipt'))
    def verified_summary(db, *args):
        assert isinstance(db, specialist_rounds._ReadSnapshot)
        assert db.execute('PRAGMA query_only').fetchone()[0] == 1
        return dict(event=dict(evidence=saved['evidence']))
    monkeypatch.setattr(actions.team_dispatch_summary, 'require_owner_summary', verified_summary)
    @contextmanager
    def metadata(root):
        with sqlite3.connect(tmp_path / 'metadata.sqlite') as db:
            db.execute('BEGIN IMMEDIATE')
            yield db
    monkeypatch.setattr(actions.project_closure, '_transaction', metadata)
    monkeypatch.setattr(actions.project_closure, 'require_open', lambda *args: None)
    monkeypatch.setattr(actions.chain_budget, 'project_status', lambda *args: dict(chain=dict(chain_id='chain')))
    verified = []
    monkeypatch.setattr(transport, 'verify_summary_completion', lambda *args: verified.append(args))
    if changed:
        with pytest.raises(ValueError, match='evidence changed'):
            with actions._current(tmp_path, 'project', 'version', 'receipt', allow_pending_context=pending_context):
                pytest.fail('changed journal must not reach the caller')
        assert verified == []
    else:
        with actions._current(tmp_path, 'project', 'version', 'receipt', allow_pending_context=pending_context) as (db, actual):
            assert actual == saved and db.in_transaction
            assert actions.team_dispatch_summary._summary_proof_call.get()['db'] is db
        assert len(verified) == 1
