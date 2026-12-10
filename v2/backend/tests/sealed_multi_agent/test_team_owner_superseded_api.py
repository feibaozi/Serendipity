"""Two ordinary coordination cases prove late paid owner work cannot override a stop."""
import asyncio
import getpass
import json
import sqlite3
from threading import Event
from time import monotonic

import httpx

from app.api import research_lab as api, research_role_transport as transport, research_team_worker as worker
from app.main import create_app
from app.research_lab import team_coordination, team_dispatch, team_owner_work
from app.research_lab.chain_budget import ResearchChain, TEAM_OBSERVATION_LIMITS
from test_research_lab_data_registration import commit, e
from test_research_lab_dialogue_u2 import ROUTE
from test_team_dispatch import sample_reply
from test_team_dispatch_summary import answer


def test_superseded_initial_owner_receipt_is_archived_without_applying_old_decision(e, monkeypatch):
    root = e.ws.root
    for module in (api, worker):
        monkeypatch.setattr(module, 'configured_route', lambda: ROUTE)
    monkeypatch.setattr(api, 'WORKSPACE_ROOT', root)
    monkeypatch.setattr(transport.model_channel, 'configured_route', lambda: ROUTE)
    project = e.f.create('银行板块拉升时，大科技是否同步走弱，可能是资金腾挪吗？', commit(e)['dataset_id'])
    ResearchChain(e.ws).create(project, TEAM_OBSERVATION_LIMITS, confirmed_by=getpass.getuser(),
        ttl_seconds=600, mode='live', team_authorization='a' * 64, role_design=True)
    entered, release = Event(), Event()
    calls, first, cases = [], {}, {}
    marker = 'late_original_owner_must_not_become_a_research_decision'

    def assignment(body):
        return json.loads(json.loads(body['minimum_delivery'])['assignment'])

    def send(route, messages, output, *, before_send, build_messages, native_request=False):
        before_send()
        assert not native_request
        slot = build_messages.__self__.purpose.split(':')[1]
        body = json.loads(messages[1]['content'])
        stage = body['stage_origin']['stage'] if slot == 'owner_work' else None
        calls.append((slot, stage))
        if stage == 'lead':
            raw = dict(business_decision=dict(initial_answer='Check independent metadata boundaries.',
                minimum_delivery='Preserve catalogue limits without market conclusions.',
                assignments=[dict(task_ref=role, role=role, goal='Check ' + role + ' metadata limits.',
                    completion_criteria='Report evidence and gaps without calculation.',
                    refs=sorted(body['materials']), depends_on=[], method_delivery=None)
                    for role in ('data', 'observer', 'custodian')]))
        elif slot in ('data', 'observer'):
            current = assignment(body)
            target_role = 'observer' if slot == 'data' else 'data'
            target, = [task for task in current['team_tasks'] if task['role'] == target_role]
            if slot == 'observer' and sum(call[0] == 'observer' for call in calls) > 1:
                raw = sample_reply('observer', 'dataset')
            else:
                if slot == 'observer':
                    assert entered.wait(30), 'First owner request never entered transport.'
                raw = dict(coordination_request=dict(kind='no_progress',
                    requirement='Coordinate metadata scope without changing independent work.',
                    impact='Only the named dependent interpretation is affected.',
                    related_task_ids=[target['task_id']], refs=['dataset']))
        elif slot == 'custodian':
            raw = sample_reply('custodian', 'dataset')
        elif stage == 'coordination':
            business = body['current_business_request']
            role = business['requester']['role']
            cases[role] = business['case_id']
            if role == 'data':
                first.update(packet=body, task_id=business['requester']['task_id'])
                raw = dict(business_decision=dict(action='revise_dependencies', reason=marker,
                    dependencies=[dict(task_id=business['requester']['task_id'],
                        depends_on=business['request']['related_task_ids'])], task_order=[], stopped_task_ids=[]))
                first['raw'] = raw
                entered.set()
                assert release.wait(30), 'Superseding ordinary owner decision did not commit.'
            else:
                assert role == 'observer' and entered.is_set()
                raw = dict(business_decision=dict(action='stop_affected', reason='Retain the unsupported data interpretation.',
                    dependencies=[], task_order=[], stopped_task_ids=business['request']['related_task_ids']))
        else:
            assert stage == 'summary', (slot, stage)
            evidence = body['current_business_request']['evidence']
            assert marker not in json.dumps(evidence)
            raw = dict(business_decision=answer(evidence, 'stop_round'))
        return dict(content=json.dumps(raw), finish_reason='stop', usage=None)

    monkeypatch.setattr(transport.model_channel, 'send_once', send)
    app = create_app()
    base = f'/api/v2/research-lab/projects/{project}/team-review'

    async def wait_for(check, message, seconds=60):
        deadline = monotonic() + seconds
        while monotonic() < deadline:
            value = check()
            if value:
                return value
            jobs = worker.jobs(root, project)
            if any(job.state in ('blocked', 'needs_reconciliation') or
                   job.state == 'waiting' and job.reason == 'owner_work_rejected' for job in jobs):
                raise AssertionError((message, calls, [job.model_dump() for job in jobs]))
            await asyncio.sleep(.05)
        raise AssertionError((message, calls, [job.model_dump() for job in worker.jobs(root, project)]))

    async def run():
        async with app.router.lifespan_context(app):
            async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url='http://127.0.0.1') as client:
                version = (await client.get(base)).json()['review_version']
                response = await client.post(base + '/jobs', json=dict(review_version=version, allow_role_projection=True))
                assert response.status_code == 202, response.text
                path = root / ('team-review-' + version + '.sqlite')
                def state():
                    if not path.exists():
                        return None
                    with sqlite3.connect(path.resolve().as_uri() + '?mode=ro', uri=True) as db:
                        return team_dispatch.status(db, version)
                try:
                    await wait_for(lambda: entered.is_set(), 'first owner enters')
                    await wait_for(lambda: first.get('task_id') and state()['tasks'][first['task_id']]['state'] == 'stopped',
                        'second owner legally stops awaiting requester')
                finally:
                    release.set()
                job = await wait_for(lambda: next((job for job in worker.jobs(root, project) if job.state == 'completed'), None),
                    'late receipt archived and independent work summarized')
                with sqlite3.connect(path.resolve().as_uri() + '?mode=ro', uri=True) as db:
                    original = team_owner_work.replay(db, version, first['packet']['owner_work_id'])
                    record = team_coordination.replay(db, version, cases['data'])
                    stopped = team_dispatch.status(db, version)['tasks'][first['task_id']]
                assert record['superseded'] and stopped['state'] == 'stopped'
                assert original['state'] == 'superseded'
                assert not any(step.get('status') == 'accepted' for step in original['steps'])
                ticket = team_owner_work.ticket(first['packet'])
                with e.ws.connection(readonly=True) as db:
                    results = [json.loads(row[0]) for row in db.execute('SELECT result FROM model_receipts WHERE request_key=?', (ticket,))]
                    assert len(results) == 1 and results[0]['status'] == 'returned'
                    assert results[0]['understanding'] == first['raw']
                    assert db.execute('SELECT count(*) FROM flow_v2_starts').fetchone()[0] == 0
                before = list(calls)
                for _ in range(2):
                    await client.get(base)
                await asyncio.sleep(.25)
                assert calls == before
                assert job.decision['action'] == 'round_stopped' and not job.decision['closed']
                (root / 'owner-superseded-proof.json').write_text(json.dumps(dict(
                    kind='fixed_provider_paid_owner_superseded', calls=calls, ticket=ticket,
                    original_owner_state=original['state'], job=job.model_dump(), actual_official_model_calls=0),
                    ensure_ascii=False, indent=2), encoding='utf-8')
    try:
        asyncio.run(run())
    finally:
        release.set()
        (root / 'owner-superseded-observation.json').write_text(json.dumps(dict(calls=calls,
            jobs=[job.model_dump() for job in worker.jobs(root, project)]), ensure_ascii=False, indent=2), encoding='utf-8')
