"""Unsent execution readiness is delivered once per waiting state, not once forever."""
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
import sqlite3

import pytest

from app.api import research_team_worker as worker
from app.research_lab.planning import seal


@pytest.fixture
def waiting(tmp_path):
    row = dict(job_id=seal(['project', 'version', 'chain', 1]), project_id='project',
        review_version='version', chain_id='chain', round_number=1, state='waiting', stage='begin',
        reason='platform_execution_blocked', plan=None, decision=None)
    ticket = seal(['actual-unreserved-technical-step'])
    with closing(sqlite3.connect(tmp_path / 'team-jobs.sqlite')) as db, db:
        db.execute('CREATE TABLE jobs(job_id TEXT PRIMARY KEY, project_id TEXT, review_version TEXT, chain_id TEXT, '
                   'round_number INT, state TEXT, stage TEXT, reason TEXT, plan TEXT, decision TEXT)')
        db.execute('INSERT INTO jobs VALUES (?,?,?,?,?,?,?,?,?,?)', tuple(row.values()))
        db.execute('CREATE TABLE receipt_wakes(job_id TEXT,ticket TEXT,PRIMARY KEY(job_id,ticket))')
        db.execute('INSERT INTO receipt_wakes VALUES (?,?)', (row['job_id'], ticket))
    return tmp_path, row, ticket


def test_proved_execution_retry_reuses_seen_notification_but_cas_delivers_once(waiting):
    root, row, ticket = waiting
    with ThreadPoolExecutor(max_workers=2) as pool:
        result = list(pool.map(lambda _: worker._apply_wake(root, row, [ticket], execution_recheck=True), range(2)))
    assert sorted(result) == [False, True]
    with closing(worker._queue(root, 'ro')) as db:
        assert [tuple(item) for item in db.execute('SELECT * FROM receipt_wakes')] == [(row['job_id'], ticket)]
        current, = db.execute('SELECT state,stage,reason FROM jobs')
        assert tuple(current) == ('running', 'begin', '')


def test_seen_semantic_notification_remains_consumed(waiting):
    root, row, ticket = waiting
    assert worker._apply_wake(root, row, [ticket]) is False
    assert worker._rows(root, 'job_id=?', (row['job_id'],))[0]['state'] == 'waiting'


@pytest.mark.parametrize('change', [dict(state='completed'), dict(stage='plan'), dict(reason='awaiting_user')])
def test_execution_recheck_flag_cannot_bypass_another_user_or_business_gate(waiting, change):
    root, row, ticket = waiting
    with pytest.raises(ValueError, match='execution recheck'):
        worker._apply_wake(root, dict(row, **change), [ticket], execution_recheck=True)


def test_only_execution_source_routes_the_technical_notification_rule(waiting, monkeypatch):
    root, row, ticket = waiting
    monkeypatch.setattr(worker, '_wake_sources', lambda selected: [('platform_execution', lambda *args: [ticket])])
    monkeypatch.setattr(worker, '_record_wake_diagnostic', lambda *args: None)
    assert worker._wake(root) is True
    assert worker._wake(root) is False
