"""Fixed normal-entry coordination dispatch; no autonomous research or formal compute."""
import asyncio
import getpass
import json
import sqlite3
from time import monotonic

import httpx

from app.api import research_lab as api, research_role_transport as transport, research_team_worker as worker
from app.main import create_app
from app.research_lab.chain_budget import ResearchChain, TEAM_OBSERVATION_LIMITS
from test_research_lab_data_registration import commit, e
from test_research_lab_dialogue_u2 import ROUTE
from test_team_dispatch import sample_reply
from test_team_dispatch_summary import answer


def test_coordination_owner_dispatches_then_summary_reviews_actual_successor(e, monkeypatch):
    root = e.ws.root
    monkeypatch.setattr(api, 'WORKSPACE_ROOT', root)
    monkeypatch.setattr(api, 'configured_route', lambda: ROUTE)
    monkeypatch.setattr(transport.model_channel, 'configured_route', lambda: ROUTE)
    monkeypatch.setattr(worker, 'configured_route', lambda: ROUTE)
    project = e.f.create('银行板块拉升时，大科技是否同步走弱，可能是资金腾挪吗？', commit(e)['dataset_id'])
    ResearchChain(e.ws).create(project, TEAM_OBSERVATION_LIMITS, confirmed_by=getpass.getuser(),
        ttl_seconds=600, mode='live', team_authorization='a' * 64, role_design=True)
    calls, identities, packets = [], {}, []

    def send(route, messages, output, *, before_send, build_messages, native_request=False):
        before_send()
        assert not native_request
        slot = build_messages.__self__.purpose.split(':')[1]
        body = json.loads(messages[1]['content'])
        stage = body['stage_origin']['stage'] if slot == 'owner_work' else None
        calls.append((slot, stage))
        if stage == 'lead':
            raw = dict(business_decision=dict(initial_answer='Check supplied catalogue boundaries.',
                minimum_delivery='Record metadata gaps without market conclusions.',
                assignments=[dict(task_ref='catalogue', role='data', goal='Check supplied catalogue boundaries.',
                    completion_criteria='State supported metadata and unresolved provenance.',
                    refs=sorted(body['materials']), depends_on=[], method_delivery=None)]))
        elif slot == 'data':
            if 'requester' not in identities:
                assigned = json.loads(json.loads(body['minimum_delivery'])['assignment'])
                identities['requester'] = assigned['task_id']
                raw = dict(coordination_request=dict(kind='no_progress',
                    requirement='A separate provenance check is needed before this branch can finish.',
                    impact='The original metadata check can resume after a concrete scheduling decision.',
                    related_task_ids=[identities['requester']], refs=['dataset']))
            else:
                raw = sample_reply('data', 'dataset')
        elif stage == 'coordination':
            packets.append(body)
            if len(packets) == 1:
                assert body['assignment_context']['stage_origin']['stage'] == 'coordination'
                raw = dict(assign_work=dict(reason='An independent metadata check is within scope.',
                    approach='Have a data task inspect the supplied provenance limits.',
                    decision_use='Resolve scheduling using an actual colleague submission.',
                    tasks=[dict(task_ref='provenance', role='data', goal='Check supplied provenance limits independently.',
                        completion_criteria='Return evidence-backed limits without calculation.',
                        refs=sorted(body['materials']), depends_on=[], method_delivery=None)]))
            else:
                assert len(packets) == 2
                raw = dict(business_decision=dict(action='set_order',
                    reason='The independent check returned; the original task can resume.',
                    dependencies=[], task_order=[identities['requester']], stopped_task_ids=[]))
        else:
            assert stage == 'summary', (slot, stage)
            evidence = body['current_business_request']['evidence']
            assert len(evidence['items']) == 2
            assert all(item['state'] == 'returned' and item['work_id'] for item in evidence['items'])
            raw = dict(business_decision=answer(evidence, 'stop_round'))
        return dict(content=json.dumps(raw), finish_reason='stop', usage=None)

    monkeypatch.setattr(transport.model_channel, 'send_once', send)
    app = create_app()
    base = f'/api/v2/research-lab/projects/{project}/team-review'

    async def run():
        async with app.router.lifespan_context(app):
            async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url='http://127.0.0.1') as client:
                version = (await client.get(base)).json()['review_version']
                response = await client.post(base + '/jobs', json=dict(review_version=version, allow_role_projection=True))
                assert response.status_code == 202, response.text
                deadline = monotonic() + 75
                while monotonic() < deadline:
                    job, = worker.jobs(root, project)
                    if job.state in ('completed', 'blocked', 'needs_reconciliation'):
                        break
                    await asyncio.sleep(.05)
                assert job.state == 'completed', (job.model_dump(), calls)
                assert job.decision['action'] == 'round_stopped'
                assert len(packets) == 2
                assert len(job.decision['branches']) == 2
                assert all(item['outcome'] == 'adopt' and item['work_id'] for item in job.decision['branches'].values())
                assert not job.decision['closed'] and not job.decision['authorized_to_execute']
                path = root / ('team-review-' + version + '.sqlite')
                with sqlite3.connect(path.resolve().as_uri() + '?mode=ro', uri=True) as db:
                    events = [json.loads(row[0]).get('event', {}) for row in db.execute('SELECT body FROM specialist_rounds ORDER BY rowid')]
                assigned, = [event for event in events if event.get('op') == 'owner_tasks_assigned']
                assert assigned['assignment_context']['stage_origin']['stage'] == 'coordination'
                assert len(assigned['assignment_context']['visible_tasks']) == 1
                assert identities['requester'] in assigned['assignment_context']['visible_tasks']
                with e.ws.connection(readonly=True) as db:
                    assert db.execute('SELECT count(*) FROM flow_v2_approvals').fetchone()[0] == 0
                    assert db.execute('SELECT count(*) FROM flow_v2_starts').fetchone()[0] == 0
                (root / 'outer-coordination-proof.json').write_text(json.dumps(dict(
                    kind='fixed_provider_non_summary_dispatch', job=job.model_dump(), calls=calls,
                    assignment=assigned, actual_official_model_calls=0, formal_approvals=0, formal_starts=0),
                    ensure_ascii=False, indent=2), encoding='utf-8')
    try:
        asyncio.run(run())
    finally:
        (root / 'outer-coordination-observation.json').write_text(json.dumps(dict(calls=calls,
            jobs=[job.model_dump() for job in worker.jobs(root, project)]),
            ensure_ascii=False, indent=2), encoding='utf-8')
