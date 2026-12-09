"""The original queued task can resume under a traceable model-only version."""
from contextlib import closing
from hashlib import sha256
import json
import sqlite3
from types import SimpleNamespace

from app.api import research_role_transport as transport, research_team_worker as worker
from app.research_lab import chain_budget, team_dispatch, team_model_authorization
from app.research_lab.planning import canonical
from test_team_dispatched_role_resume import dispatched_role, env, initial_owner, lead_start, ledger
from test_research_lab_dialogue_u2 import ROUTE


def test_waiting_original_job_reopens_unreserved_failure_after_same_scope_model_consent(dispatched_role, monkeypatch):
    scene = dispatched_role
    root, project, version, chain = (scene[key] for key in ('root', 'project', 'version', 'chain'))
    job = worker.enqueue(root, project, version, lambda **kwargs: scene['provider'])
    task_id, packet = scene['role_task_id'], scene['role_packet']
    ticket = transport.task_ticket(project, version, packet)
    with closing(sqlite3.connect(scene['path'])) as db, db:
        team_dispatch.collect(db, version, task_id, binding=packet['binding'],
                              error=team_dispatch.UNRESERVED_TRANSPORT_ERROR)
        prefix = team_dispatch._history(db, version)
    before = ledger(scene)
    with scene['workspace'].connection(readonly=True) as db:
        original_chain = db.execute('SELECT document FROM research_chains WHERE chain_id=?', (chain,)).fetchone()[0]
    now = json.loads(original_chain)['expires_at'] + 1
    clock = SimpleNamespace(time=lambda: now)
    monkeypatch.setattr(chain_budget, 'time', clock)
    monkeypatch.setattr(team_model_authorization, 'time', clock)
    monkeypatch.setattr(worker, 'configured_route', lambda: ROUTE)
    assert worker.consume_one(root, job_id=job.job_id)
    waiting, = worker.jobs(root, project)
    assert waiting.state == 'waiting' and waiting.reason == 'team_model_authorization_expired'
    assert ledger(scene) == before and not scene['resume_calls']
    assert not worker.consume_one(root)

    objective = 'Engineering fixture for standing model-only consent in this project and review.'
    evidence = canonical(dict(kind='user_goal_instruction_evidence', thread_id='fixture-thread',
        objective=objective, objective_sha256=sha256(objective.encode()).hexdigest(),
        effective_grant=False, ui_approval=False, external_material=False)).encode()
    root_scope = chain_budget.project_status(root, project)['scope_hash']
    reviewed = dict(mode='continuous_same_scope', model_purpose='team_research', project=project,
                    review_version=version, root_scope=root_scope, model=ROUTE['model'],
                    endpoint=ROUTE['endpoint'], user_valid_until=None, formal_compute=False)
    with scene['workspace'].connection() as db:
        db.execute('BEGIN IMMEDIATE')
        source = team_model_authorization.record_standing_consent(
            db, chain, project, version, evidence_bytes=evidence, evidence_sha256=sha256(evidence).hexdigest(),
            reviewed_consent=reviewed, route=ROUTE)

    assert worker.consume_one(root)
    current, = worker.jobs(root, project)
    assert current.job_id == job.job_id and current.state == 'completed'
    assert scene['resume_calls'] == ['data', 'owner_work']
    after = ledger(scene)
    for table in before:
        assert after[table][:len(before[table])] == before[table]
    receipt, = [row for row in after['model_receipts'] if row['request_key'] == ticket]
    grant, = [json.loads(row['document']) for row in after['model_grants'] if row['grant_id'] == receipt['grant_id']]
    assert grant['review_version'] == version
    with scene['workspace'].connection(readonly=True) as db:
        assert db.execute('SELECT document FROM research_chains WHERE chain_id=?', (chain,)).fetchone()[0] == original_chain
        lease = team_model_authorization.require_model_version(db, chain, project, version, 1,
            grant['model_authorization_binding'], purpose=grant['purpose'], route=ROUTE, current=False)
        assert lease['event']['consent_binding'] == source['binding']
        assert db.execute('SELECT count(*) FROM flow_v2_starts').fetchone()[0] == 0
    with closing(sqlite3.connect(scene['path'])) as db:
        rows = team_dispatch._history(db, version)
        assert rows[:len(prefix)] == prefix
        assert len([row for row in rows if row['event']['op'] == 'dispatch']) == 1
    assert not worker.consume_one(root)
    assert ledger(scene) == after
