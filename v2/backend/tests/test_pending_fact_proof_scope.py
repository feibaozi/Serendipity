"""Discovery scopes share successful history without carrying current authority."""
from contextlib import closing
import sqlite3

from app.research_lab import team_owner_work as owner, team_dispatch_summary as summary


def test_pending_keeps_each_existing_active_state_and_skips_completed(monkeypatch):
    states = ['claimed', 'ready', 'waiting', 'no_progress', 'paused', 'completed', 'applying']
    records = [dict(owner_work_id=state, project='p', stage_origin=dict(stage='summary'),
                    activation={}, state=state, claim={}, ticket=state) for state in states]
    monkeypatch.setattr(owner, 'records', lambda *_: records)
    monkeypatch.setattr(owner.team, '_history', lambda *_: [])
    monkeypatch.setattr(owner.summary_work, 'ready', lambda *_: True)
    monkeypatch.setattr(owner, '_runnable', lambda db, version, state:
                        state['state'] in ('claimed', 'ready', 'waiting'))
    monkeypatch.setattr(owner, '_work_resume_candidate', lambda db, version, state:
                        {} if state['state'] == 'no_progress' else None)
    monkeypatch.setattr(owner._stall(), 'candidate', lambda db, version, state:
                        {} if state['state'] == 'paused' else None)
    with closing(sqlite3.connect(':memory:')) as db:
        assert {item['owner_work_id'] for item in owner.pending(db, 'v', 'p')} == set(states[:5])
        assert not db.in_transaction


def test_facts_share_complete_proof_only_inside_one_call_and_invalidate_on_write(monkeypatch):
    calls = []
    monkeypatch.setattr(summary.dispatch, '_history', lambda *_: [])
    monkeypatch.setattr(summary.dispatch, '_state', lambda *_: dict(phase='primary_assigned', state='awaiting_summary'))
    monkeypatch.setattr(summary, '_eligible', lambda *_: True)
    def prove(db, version, receipt, *, applying=False):
        calls.append(receipt)
        return dict(value=db.execute('SELECT value FROM versions').fetchone()[0])
    monkeypatch.setattr(summary, '_require_owner_summary', prove)
    def packet(db, version, rows, state):
        first = summary.require_owner_summary(db, version, 'saved')
        assert summary.require_owner_summary(db, version, 'saved') == first
        return first
    monkeypatch.setattr(summary, '_facts_packet', packet)
    with closing(sqlite3.connect(':memory:')) as db:
        db.execute('CREATE TABLE versions(value INT)')
        db.execute('INSERT INTO versions VALUES (1)')
        assert summary.facts(db, 'v')['evidence'] == dict(value=1)
        assert calls == ['saved']
        assert summary.facts(db, 'v')['evidence'] == dict(value=1)
        assert calls == ['saved', 'saved']
        def changed_packet(db, version, rows, state):
            summary.require_owner_summary(db, version, 'saved')
            db.execute('UPDATE versions SET value=2')
            return summary.require_owner_summary(db, version, 'saved')
        monkeypatch.setattr(summary, '_facts_packet', changed_packet)
        assert summary.facts(db, 'v')['evidence'] == dict(value=2)
        assert calls == ['saved'] * 4
        assert db.in_transaction
        assert db.execute('SELECT value FROM versions').fetchone()[0] == 2
