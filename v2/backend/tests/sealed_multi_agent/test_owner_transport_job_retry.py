"""Narrow technical retry predicate with stubbed source-proof leaves and real queue."""
from contextlib import contextmanager
from copy import deepcopy
import getpass
import json
import sqlite3
from types import SimpleNamespace

import pytest

from app.api import research_team_worker as worker
from app.research_lab import team_owner_work
from app.research_lab.planning import seal


@pytest.fixture
def scenario(tmp_path, monkeypatch):
    root = tmp_path / 'workspace'
    root.mkdir()
    journal = root / 'journal.sqlite'
    sqlite3.connect(journal).close()
    project, version, chain = 'project', 'a' * 64, 'b' * 32
    job_id = seal([project, version, chain, 1])
    with sqlite3.connect(root / 'team-jobs.sqlite') as db:
        db.execute('CREATE TABLE jobs(job_id TEXT PRIMARY KEY,project_id TEXT,review_version TEXT,chain_id TEXT,'
            'round_number INTEGER,state TEXT,stage TEXT,reason TEXT,plan TEXT,decision TEXT)')
        db.execute('INSERT INTO jobs VALUES (?,?,?,?,?,?,?,?,?,?)', (job_id, project, version, chain, 1,
            'blocked', 'begin', 'owner_work_transport_unavailable', 'null', 'null'))
        db.execute('CREATE TABLE receipt_wakes(job_id TEXT,ticket TEXT,PRIMARY KEY(job_id,ticket))')
        db.execute('INSERT INTO receipt_wakes VALUES (?,?)', (job_id, 'previous-consumed-wake'))
    with sqlite3.connect(root / 'metadata.sqlite') as db:
        db.execute('CREATE TABLE chain_model_links(request_key TEXT,grant_id TEXT)')
        db.execute('CREATE TABLE model_receipts(request_key TEXT,grant_id TEXT)')
        db.execute('CREATE TABLE model_grants(grant_id TEXT,document TEXT)')
    packet = dict(owner_work_id='owner', binding='step')
    candidates = [dict(state='claimed', owner_work_id='owner', packet=packet, ticket='original-ticket')]
    projection_calls = []

    def project_wire(slot, value, *, claim):
        projection_calls.append((slot, deepcopy(value), claim))
        return value

    provider = SimpleNamespace(chain=chain, owner=getpass.getuser(), _projected=project_wire,
        _messages=lambda value: [dict(role='user', content=json.dumps(value, sort_keys=True))])

    @contextmanager
    def ledger(_):
        with sqlite3.connect(root / 'metadata.sqlite') as db:
            yield db

    monkeypatch.setattr(worker.dialogue, 'connection', ledger)
    monkeypatch.setattr(worker.dialogue, 'read_dialogue', lambda *_: {})
    monkeypatch.setattr(worker.project_closure, 'status', lambda *_: dict(closed=False))
    monkeypatch.setattr(worker.review, 'context', lambda *_: ('question', {}, version, journal))
    monkeypatch.setattr(worker, '_binding', lambda *args, **kwargs: dict(owner=getpass.getuser()))
    monkeypatch.setattr(team_owner_work, 'pending', lambda *_: deepcopy(candidates))

    def request(**changes):
        job, = worker.jobs(root, project)
        fields = dict(review_version=version, expected_state_hash=seal(job.model_dump()),
                      request_id='c' * 64, reason='Verified engineering correction of source projection.')
        fields.update(changes)
        return worker.retry_job(root, project, job_id, factory=lambda **_: provider, **fields)

    return SimpleNamespace(root=root, project=project, version=version, job_id=job_id,
        candidates=candidates, provider=provider, projection_calls=projection_calls, request=request)


def test_exact_unreserved_owner_block_retries_once_and_preserves_consumed_wake(scenario):
    s = scenario
    original_hash = seal(worker.jobs(s.root, s.project)[0].model_dump())
    first = s.request()
    assert first.state == 'running' and first.stage == 'begin'
    assert s.request(expected_state_hash=original_hash) == first
    assert s.projection_calls == [('owner_work', dict(owner_work_id='owner', binding='step'), 'original-ticket')]
    with sqlite3.connect(s.root / 'team-jobs.sqlite') as db:
        assert db.execute('SELECT count(*) FROM job_retry_requests').fetchone()[0] == 1
        assert db.execute('SELECT ticket FROM receipt_wakes').fetchall() == [('previous-consumed-wake',)]


@pytest.mark.parametrize('state,stage,reason', [
    ('blocked', 'begin', 'specialist_review_incomplete'),
    ('blocked', 'begin', 'coordination_receipt_rejected'),
    ('blocked', 'plan', 'owner_work_transport_unavailable'),
    ('completed', 'begin', 'owner_work_transport_unavailable')])
def test_business_and_other_stage_blocks_are_not_released(scenario, state, stage, reason):
    s = scenario
    with sqlite3.connect(s.root / 'team-jobs.sqlite') as db:
        db.execute('UPDATE jobs SET state=?,stage=?,reason=?', (state, stage, reason))
    with pytest.raises(ValueError):
        s.request()
    assert not s.projection_calls
    assert worker.jobs(s.root, s.project)[0].state == state


@pytest.mark.parametrize('table', ['model_receipts', 'chain_model_links'])
def test_reserved_or_unknown_claim_must_use_original_ticket_reconciliation(scenario, table):
    s = scenario
    with sqlite3.connect(s.root / 'metadata.sqlite') as db:
        db.execute('INSERT INTO ' + table + '(request_key) VALUES (?)', ('original-ticket',))
    with pytest.raises(ValueError, match='reserved owner transport'):
        s.request()
    assert not s.projection_calls
    assert worker.jobs(s.root, s.project)[0].state == 'blocked'


@pytest.mark.parametrize('fault', ['missing', 'multiple', 'unclaimed', 'invalid_projection'])
def test_ambiguous_or_invalid_current_claim_does_not_resume(scenario, fault):
    s = scenario
    if fault == 'missing':
        s.candidates.clear()
    elif fault == 'multiple':
        s.candidates.append(dict(state='claimed', packet=dict(binding='other'), ticket='other-ticket'))
    elif fault == 'unclaimed':
        s.candidates[0].update(state='ready', packet=None)
    else:
        def fail(*args, **kwargs):
            raise ValueError('Current source proof is invalid')
        s.provider._projected = fail
    with pytest.raises(ValueError):
        s.request()
    assert worker.jobs(s.root, s.project)[0].state == 'blocked'


def test_stale_state_hash_cannot_release_even_valid_claim(scenario):
    with pytest.raises(ValueError, match='unchanged reconciliation'):
        scenario.request(expected_state_hash='f' * 64)
    assert not scenario.projection_calls


@pytest.mark.parametrize('used_table', [None, 'model_receipts', 'chain_model_links'])
def test_unreserved_grant_is_allowed_but_same_wire_used_elsewhere_is_not(scenario, used_table):
    s = scenario
    wire = s.provider._messages(s.candidates[0]['packet'])
    grant = dict(project_id=s.project, purpose='precompute_team:owner_work', packet_hash=seal(wire))
    with sqlite3.connect(s.root / 'metadata.sqlite') as db:
        db.execute('INSERT INTO model_grants VALUES (?,?)', ('orphan-grant', json.dumps(grant)))
        if used_table:
            db.execute('INSERT INTO ' + used_table + ' VALUES (?,?)', ('other-ticket', 'orphan-grant'))
    if used_table:
        with pytest.raises(ValueError, match='existing transport reservation'):
            s.request()
        assert worker.jobs(s.root, s.project)[0].state == 'blocked'
    else:
        assert s.request().state == 'running'
