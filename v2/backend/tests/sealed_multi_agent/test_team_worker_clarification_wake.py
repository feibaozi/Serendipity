"""The queue consumes one domain-proved clarification wake on its original job."""
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
import sqlite3

import pytest

from app.api import research_team_worker as worker
from app.research_lab import chain_budget, team_dispatch, team_dispatch_summary, team_user_clarification
from app.research_lab.planning import seal
from test_team_lead_owner_transport import env, initial_owner, lead_start


@pytest.fixture
def clarification_job(initial_owner, monkeypatch):
    source = initial_owner
    root, project, version = source['root'], source['project'], source['version']
    job = worker.enqueue(root, project, version, lambda **kwargs: source['provider'])
    row, = worker._rows(root, 'job_id=?', (job.job_id,))
    prior = '1' * 64
    binding = '2' * 64
    proof = dict(project=project, job_id=job.job_id, chain_id=job.chain_id, review_version=version,
                 previous_summary_receipt=prior)
    pending_calls = []

    def pending(db, actual_version):
        assert actual_version == version
        pending_calls.append(actual_version)
        return [dict(binding=binding, summary_receipt=prior)]

    def require(db, actual_project, actual_version, actual_binding):
        assert (actual_project, actual_version, actual_binding) == (project, version, binding)
        return dict(scope={key: value for key, value in proof.items() if key != 'review_state'})

    monkeypatch.setattr(team_dispatch_summary, 'pending_user_clarifications', pending)
    monkeypatch.setattr(team_dispatch_summary, 'status',
                        lambda db, version: dict(state=proof.get('review_state', 'awaiting_summary')))
    monkeypatch.setattr(team_user_clarification, 'require_evidence', require)

    def finish(action, plan=None):
        decision = dict(action=action, summary_receipt=prior)
        worker._mark(root, row, 'completed', 'plan', decision=decision, plan=plan)
        return decision

    def hint():
        # The source validator is a unit seam here. The actual typed source
        # proof and its journal writer have their own domain acceptance.
        with closing(sqlite3.connect(source['path'])) as db, db:
            rows = team_dispatch._history(db, version)
            team_dispatch._append(db, version, rows, dict(op='user_clarification', clarification_binding=binding))

    return source, job, finish, hint, proof, pending_calls


@pytest.mark.parametrize('action,plan', [
    ('ask_user', None),
    ('plan_review_needed', dict(kind='role_design_preview')),
])
def test_completed_job_wakes_once_and_keeps_bound_predecessor(clarification_job, action, plan):
    source, job, finish, hint, proof, pending_calls = clarification_job
    root = source['root']
    decision = finish(action, plan)
    assert not worker._wake(root) and not pending_calls
    hint()
    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(lambda _: worker._wake(root), range(2)))
    assert sorted(results) == [False, True]
    awakened, = worker.jobs(root, job.project_id)
    assert awakened.job_id == job.job_id and awakened.chain_id == job.chain_id
    assert awakened.review_version == job.review_version and awakened.round_number == job.round_number
    assert (awakened.state, awakened.stage, awakened.reason) == ('running', 'begin', '')
    assert awakened.decision == decision and awakened.plan == plan
    finish(action, plan)
    assert not worker._wake(root)
    with closing(worker._queue(root, 'ro')) as db:
        recorded = [tuple(row) for row in db.execute('SELECT job_id,ticket FROM receipt_wakes')]
    assert recorded == [(job.job_id, seal(['user_clarification', job.job_id, '2'*64, proof['previous_summary_receipt']]))]
    assert source['calls'] == []


@pytest.mark.parametrize('invalid', ['stopped', 'chain', 'job', 'prior', 'action', 'plan', 'stale'])
def test_completed_job_rejects_an_ineligible_clarification(clarification_job, invalid):
    source, job, finish, hint, proof, _ = clarification_job
    finish('round_stopped' if invalid == 'action' else 'plan_review_needed',
           dict(kind='other') if invalid == 'plan' else dict(kind='role_design_preview'))
    hint()
    if invalid == 'chain':
        proof['chain_id'] = 'other chain'
    elif invalid == 'job':
        proof['job_id'] = 'f'*64
    elif invalid == 'prior':
        proof['previous_summary_receipt'] = 'f'*64
    elif invalid == 'stale':
        proof['review_state'] = 'stale'
    elif invalid == 'stopped':
        chain_budget.ResearchChain(source['workspace']).stop(job.chain_id, 'user_stop', '停止')
    assert not worker._wake(source['root'])
    unchanged, = worker.jobs(source['root'], job.project_id)
    assert unchanged.state == 'completed' and unchanged.stage == 'plan'
    assert source['calls'] == []
