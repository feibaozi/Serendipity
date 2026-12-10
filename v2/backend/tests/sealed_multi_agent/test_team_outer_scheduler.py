"""Every proved wake uses one atomic queue transition and safe diagnostics."""
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
import json
import sqlite3

import pytest

from app.api import research_team_worker as worker


@pytest.fixture
def queued(tmp_path):
    with sqlite3.connect(tmp_path / 'team-jobs.sqlite') as db:
        db.execute('''CREATE TABLE jobs(job_id TEXT PRIMARY KEY,project_id TEXT,review_version TEXT,
            chain_id TEXT,round_number INTEGER,state TEXT,stage TEXT,reason TEXT,plan TEXT,decision TEXT)''')
        db.execute('INSERT INTO jobs VALUES (?,?,?,?,?,?,?,?,?,?)',
                   ('job', 'project', 'v'*64, 'chain', 1, 'waiting', 'summary', 'awaiting_input', None, None))
    row, = worker._rows(tmp_path, '1=1')
    return tmp_path, row


@pytest.mark.parametrize('field,value', [
    ('state', 'needs_reconciliation'), ('stage', 'plan'), ('reason', 'changed_wait'),
    ('plan', '{"kind":"changed"}'), ('decision', '{"action":"wait_material"}'),
    ('review_version', 'other-version'), ('chain_id', 'other-chain'),
    ('project_id', 'other-project'), ('round_number', 2),
])
def test_stale_queue_view_cannot_consume_ticket(queued, field, value):
    root, original = queued
    with closing(worker._queue(root, 'rw')) as db, db:
        db.execute('UPDATE jobs SET ' + field + '=? WHERE job_id=?', (value, original['job_id']))
    assert not worker._apply_wake(root, original, ['proved-ticket'])
    with closing(worker._queue(root, 'ro')) as db:
        assert db.execute('SELECT count(*) FROM receipt_wakes').fetchone()[0] == 0
    current, = worker._rows(root, '1=1')
    assert worker._apply_wake(root, current, ['proved-ticket'])


def test_competing_wake_consumers_apply_and_record_once(queued):
    root, original = queued
    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(lambda _: worker._apply_wake(root, original, ['event', 'event']), range(2)))
    assert sorted(results) == [False, True]
    current, = worker._rows(root, '1=1')
    assert (current['state'], current['stage'], current['reason']) == ('running', 'summary', '')
    with closing(worker._queue(root, 'ro')) as db:
        assert [tuple(row) for row in db.execute('SELECT * FROM receipt_wakes')] == [('job', 'event')]


def test_completed_and_waiting_events_share_consumption_semantics(queued):
    root, original = queued
    with closing(worker._queue(root, 'rw')) as db, db:
        db.execute("UPDATE jobs SET state='completed',stage='plan',decision=?,plan=?", (
            json.dumps(dict(action='ask_user', summary_receipt='summary')),
            json.dumps(dict(kind='role_design_preview'))))
    completed, = worker._rows(root, '1=1')
    assert worker._apply_wake(root, completed, ['clarification', 'supplement'])
    current, = worker._rows(root, '1=1')
    assert current['state'] == 'running' and current['stage'] == 'begin'
    assert current['decision'] == completed['decision'] and current['plan'] == completed['plan']
    with closing(worker._queue(root, 'rw')) as db, db:
        db.execute("UPDATE jobs SET state='completed',stage='plan'")
    repeated, = worker._rows(root, '1=1')
    assert not worker._apply_wake(root, repeated, ['clarification', 'supplement'])


def test_bad_source_records_safe_diagnostic_and_independent_source_wakes(queued, monkeypatch):
    root, original = queued
    def denied(*args):
        raise PermissionError('secret source material at C:/private/location')
    monkeypatch.setattr(worker, '_wake_sources', lambda row: [
        ('denied', denied), ('independent', lambda *args: iter(['authorized-event']))])
    assert worker._wake(root)
    current, = worker._rows(root, '1=1')
    assert current['state'] == 'running'
    with closing(worker._queue(root, 'ro')) as db:
        diagnostic, = [dict(row) for row in db.execute('SELECT * FROM wake_diagnostics')]
        assert diagnostic['source'] == 'denied'
        assert diagnostic['error_type'] == 'PermissionError' and diagnostic['rule'] == 'wake_permission_denied'
        assert diagnostic['status'] == 'active'
        assert 'secret' not in str(diagnostic) and 'private' not in str(diagnostic)
        assert [tuple(row) for row in db.execute('SELECT * FROM receipt_wakes')] == [('job', 'authorized-event')]


def test_diagnostic_resolution_preserves_failure_identity_without_duplicate_rows(queued):
    root, original = queued
    for _ in range(2):
        worker._record_wake_diagnostic(root, original, 'source', ValueError('untrusted detail'))
    with closing(worker._queue(root, 'ro')) as db:
        before, = [dict(row) for row in db.execute('SELECT * FROM wake_diagnostics')]
    worker._record_wake_diagnostic(root, original, 'source')
    worker._record_wake_diagnostic(root, original, 'source')
    with closing(worker._queue(root, 'ro')) as db:
        after, = [dict(row) for row in db.execute('SELECT * FROM wake_diagnostics')]
    assert after == dict(before, status='resolved')


def test_successful_poll_does_not_create_diagnostic_storage(queued):
    root, original = queued
    worker._record_wake_diagnostic(root, original, 'healthy')
    with closing(worker._queue(root, 'ro')) as db:
        assert not db.execute("SELECT 1 FROM sqlite_master WHERE name='wake_diagnostics'").fetchone()


def test_ready_source_wakes_without_waiting_for_unrelated_discovery(queued, monkeypatch):
    root, original = queued
    def unrelated(*args):
        raise AssertionError('An already-proved wake must not wait for unrelated discovery')
    monkeypatch.setattr(worker, '_wake_sources', lambda row: [
        ('ready', lambda *args: iter(['event'])), ('unrelated', unrelated)])
    assert worker._wake(root)
    current, = worker._rows(root, '1=1')
    assert current['state'] == 'running'


def test_consumed_source_does_not_hide_fresh_independent_wake(queued, monkeypatch):
    root, original = queued
    assert worker._apply_wake(root, original, ['consumed'])
    with closing(worker._queue(root, 'rw')) as db, db:
        db.execute("UPDATE jobs SET state='waiting'")
    monkeypatch.setattr(worker, '_wake_sources', lambda row: [
        ('old', lambda *args: iter(['consumed'])), ('fresh', lambda *args: iter(['new']))])
    assert worker._wake(root)
    with closing(worker._queue(root, 'ro')) as db:
        assert {r['ticket'] for r in db.execute('SELECT ticket FROM receipt_wakes')} == {'consumed', 'new'}


def test_pending_job_discovers_new_user_context_before_full_panel():
    assert worker._wake_sources(dict(state='waiting', reason='platform_execution_blocked'))[0][0] == 'user_delivery_intent'
