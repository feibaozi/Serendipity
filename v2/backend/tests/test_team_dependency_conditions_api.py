"""Fixed normal-entry proof of submission versus exact reviewed-work dependencies."""
import asyncio
import getpass
import json
import sqlite3
from threading import Event
from time import monotonic

import httpx
import pytest

from app.api import research_lab as api, research_role_transport as transport, research_team_worker as worker
from app.main import create_app
from app.research_lab.chain_budget import ResearchChain, TEAM_OBSERVATION_LIMITS
from test_research_lab_data_registration import commit, e
from test_research_lab_dialogue_u2 import ROUTE
from test_team_dispatch import sample_reply
from test_team_dispatch_summary import answer


def _run_dependency_conditions(e, monkeypatch, *, reject_wrong_version=False, nonadopt=False):
    root = e.ws.root
    monkeypatch.setattr(api, 'WORKSPACE_ROOT', root)
    monkeypatch.setattr(api, 'configured_route', lambda: ROUTE)
    monkeypatch.setattr(transport.model_channel, 'configured_route', lambda: ROUTE)
    monkeypatch.setattr(worker, 'configured_route', lambda: ROUTE)
    project = e.f.create('银行板块拉升时，大科技是否同步走弱，可能是资金腾挪吗？', commit(e)['dataset_id'])
    ResearchChain(e.ws).create(project, TEAM_OBSERVATION_LIMITS, confirmed_by=getpass.getuser(),
        ttl_seconds=600, mode='live', team_authorization='a' * 64, role_design=True)
    calls, review_attempts, parent_versions = [], [], []
    ordinary_started = Event()

    def records():
        path, = root.glob('team-review-*.sqlite')
        with sqlite3.connect(path.resolve().as_uri() + '?mode=ro', uri=True) as db:
            return [dict(binding=binding, **json.loads(body)) for binding, body in
                db.execute('SELECT binding,body FROM specialist_rounds ORDER BY rowid')]

    def adopted_parent(rows):
        return [row for row in rows if row.get('event', {}).get('op') == 'work_review_applied'
            and any(item['role'] == 'data' and item['outcome'] == 'adopt'
                and item['work_id'] in parent_versions for item in row['event']['review']['items'])]

    def sender(route, messages, output, *, before_send, build_messages, native_request=False):
        assert not native_request
        before_send()
        slot = build_messages.__self__.purpose.split(':')[1]
        body = json.loads(messages[1]['content'])
        stage = body['stage_origin']['stage'] if slot == 'owner_work' else None
        calls.append([slot, stage])
        if stage == 'lead':
            assignments = []
            for label, role, reviewed in [('parent', 'data', False), ('ordinary', 'custodian', False), ('reviewed', 'clarification', True)]:
                assignments.append(dict(task_ref=label, role=role,
                    goal='Preserve the catalogue limits for ' + label,
                    completion_criteria='Provide source-bound limits without market calculation.',
                    refs=sorted(body['materials']), depends_on=[] if label == 'parent' else ['parent'],
                    review_dependencies=['parent'] if reviewed else [], method_delivery=None))
            raw = dict(business_decision=dict(initial_answer='Check the synthetic catalogue and its limitations.',
                minimum_delivery='Separate source limits from any claim about the market mechanism.', assignments=assignments))
        elif slot in ('data', 'custodian', 'clarification'):
            if slot == 'custodian':
                assert not adopted_parent(records()), 'Submission-only work must not need owner adoption.'
                ordinary_started.set()
            if slot == 'clarification':
                reviews = adopted_parent(records())
                assert len(reviews) == 1, 'Reviewed dependency cannot run before exact-work adoption is applied.'
            raw = sample_reply(slot, 'dataset')
        elif stage == 'task_review':
            # Four worker slots permit the ordinary branch while this review is pending.
            assert ordinary_started.wait(10), 'Submission-only downstream was blocked by an unrelated review.'
            evidence = body['current_business_request']['evidence']
            parent, = [item for item in evidence['items'] if item['role'] == 'data']
            if parent['work_id'] not in parent_versions:
                parent_versions.append(parent['work_id'])
            rows = records()
            assert not any(row.get('event', {}).get('op') == 'dispatch'
                and row['event'].get('role') == 'clarification' for row in rows)
            selected = dict(task_id=parent['task_id'], work_id=parent['work_id'], role=parent['role'],
                outcome='adopt', reason='Retain the actual catalogue limitation for downstream scope checking.',
                basis='The parent submission and its cited registered synthetic source.')
            if nonadopt and review_attempts:
                unresolved = [row for row in rows if row.get('event', {}).get('op') == 'work_review_applied'
                    and any(item['work_id'] == parent['work_id'] and item['outcome'] == 'unresolved'
                        for item in row['event']['review']['items'])]
                assert len(unresolved) == 1 and not adopted_parent(rows)
                # This is the owner's explicit disposition, not an automatic platform stop.
                raw = dict(business_decision=dict(action='stop_affected',
                    reason='The parent version does not justify the reviewed branch; stop only its affected downstream.',
                    dependencies=[], task_order=[], stopped_task_ids=body['current_business_request']['dependent_task_ids']))
                return dict(content=json.dumps(raw), finish_reason='stop', usage=None)
            if nonadopt:
                selected.update(outcome='unresolved',
                    reason='The source limitation is real, but does not justify the requested downstream interpretation.')
            if reject_wrong_version and not review_attempts:
                selected['work_id'] = 'f' * 64
            elif reject_wrong_version:
                rejected = [row for row in rows if row.get('event', {}).get('op') == 'result'
                    and row['event'].get('status') == 'rejected'
                    and 'review_work' in row['event'].get('raw', {})]
                assert len(rejected) == 1
                assert not adopted_parent(rows)
            review_attempts.append(selected['work_id'])
            raw = dict(review_work=dict(items=[selected], reason='Review only this applicable parent version.'))
        else:
            assert stage == 'summary', (slot, stage)
            evidence = body['current_business_request']['evidence']
            assert len(evidence['items']) == 3
            if nonadopt:
                gated, = [item for item in evidence['items'] if item['role'] == 'clarification']
                assert gated['state'] == 'stopped' and gated['work_id'] is None
                assert all(item['state'] == 'returned' and item['work_id']
                    for item in evidence['items'] if item['role'] != 'clarification')
            else:
                assert all(item['state'] == 'returned' and item['work_id'] for item in evidence['items'])
            decision = answer(evidence, 'stop_round')
            decision['reason'] = 'All three source-bound submissions are reviewed; synthetic metadata cannot answer the original causal question.'
            raw = dict(business_decision=decision)
        return dict(content=json.dumps(raw), finish_reason='stop', usage=None)

    monkeypatch.setattr(transport.model_channel, 'send_once', sender)
    app = create_app()
    base = f'/api/v2/research-lab/projects/{project}/team-review'

    async def run():
        async with app.router.lifespan_context(app):
            async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url='http://127.0.0.1') as client:
                response = await client.get(base)
                assert response.status_code == 200, response.text
                version = response.json()['review_version']
                queued = await client.post(base + '/jobs', json=dict(review_version=version, allow_role_projection=True))
                assert queued.status_code == 202, queued.text
                deadline = monotonic() + 90
                while monotonic() < deadline:
                    job, = worker.jobs(root, project)
                    if job.state in ('completed', 'blocked', 'needs_reconciliation'):
                        break
                    await asyncio.sleep(.05)
                assert job.state == 'completed', (job.model_dump(), calls)
                assert job.decision['action'] == 'round_stopped' and job.plan is None
                assert not job.decision['closed'] and not job.decision['authorized_to_execute']
                assert len(review_attempts) == (2 if reject_wrong_version else 1)
                assert len(parent_versions) == 1 and review_attempts[-1] == parent_versions[0]
                rows = records()
                applied, = [row for row in rows if row.get('event', {}).get('op') == 'work_review_applied'
                    and any(item['work_id'] == parent_versions[0] for item in row['event']['review']['items'])]
                dispatched = [(index, row['event']) for index, row in enumerate(rows) if row.get('event', {}).get('op') == 'dispatch']
                ordinary_index, = [index for index, event in dispatched if event['role'] == 'custodian']
                coordination_binding = None
                reviewed_index = None
                if nonadopt:
                    assert not adopted_parent(rows)
                    assert not any(event['role'] == 'clarification' for _, event in dispatched)
                    effect, = [row for row in rows if row.get('event', {}).get('op') == 'task_review_coordination']
                    assert effect['event']['source']['work_id'] == parent_versions[0]
                    assert effect['event']['decision']['action'] == 'stop_affected'
                    coordination_binding = effect['binding']
                    assert ordinary_index < rows.index(applied) < rows.index(effect)
                    owner_application, = [row for row in rows if row.get('event', {}).get('op') == 'application'
                        and row['event'].get('application') == dict(kind='business_decision', binding=coordination_binding)]
                    assert rows.index(effect) < rows.index(owner_application)
                else:
                    reviewed_index, = [index for index, event in dispatched if event['role'] == 'clarification']
                    assert ordinary_index < rows.index(applied) < reviewed_index
                assert len(job.decision['branches']) == 3
                assert all(item['outcome'] == ('unresolved' if nonadopt and item['role'] == 'clarification' else 'adopt')
                    for item in job.decision['branches'].values())
                with e.ws.connection(readonly=True) as db:
                    assert db.execute('SELECT count(*) FROM flow_v2_approvals').fetchone()[0] == 0
                    assert db.execute('SELECT count(*) FROM flow_v2_starts').fetchone()[0] == 0
                (root / 'dependency-conditions-proof.json').write_text(json.dumps(dict(
                    kind='fixed_provider_dependency_conditions', job=job.model_dump(), calls=calls,
                    review_attempts=review_attempts, applicable_parent_work=parent_versions[0],
                    adoption_binding=None if nonadopt else applied['binding'], ordinary_dispatch_index=ordinary_index,
                    adoption_index=None if nonadopt else rows.index(applied), reviewed_dispatch_index=reviewed_index,
                    review_binding=applied['binding'], explicit_stop_binding=coordination_binding, nonadopt=nonadopt,
                    formal_approvals=0, formal_starts=0, official_model_calls=0),
                    ensure_ascii=False, indent=2), encoding='utf-8')
    try:
        asyncio.run(run())
    finally:
        (root / 'dependency-conditions-observation.json').write_text(json.dumps(dict(calls=calls,
            jobs=[job.model_dump() for job in worker.jobs(root, project)]),
            ensure_ascii=False, indent=2), encoding='utf-8')


@pytest.mark.parametrize('reject_wrong_version', [False, True])
def test_submission_dependency_runs_while_review_dependency_waits_for_exact_work(e, monkeypatch, reject_wrong_version):
    _run_dependency_conditions(e, monkeypatch, reject_wrong_version=reject_wrong_version)


def test_nonadopted_parent_keeps_owner_actionable_until_explicit_downstream_stop(e, monkeypatch):
    _run_dependency_conditions(e, monkeypatch, nonadopt=True)
