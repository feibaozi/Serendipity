"""Fixed provider acceptance of persistent review followed by ordinary owner work.

The bank/technology question is an original lab case. Responses below are
engineering fixtures, not autonomous research or a claim about market behaviour.
"""
import asyncio
import getpass
import json
import sqlite3
from datetime import datetime, timedelta, timezone
from threading import Event
from time import monotonic

import httpx

from app.api import research_lab as api, research_role_transport as transport, research_team_worker as worker
from app.api import research_team_round as review
from app.main import create_app
from app.research_lab.chain_budget import ResearchChain, TEAM_OBSERVATION_LIMITS
from test_research_lab_data_registration import commit, e
from test_research_lab_dialogue_u2 import ROUTE
from test_team_dispatch import sample_reply
from test_team_dispatch_summary import answer


def _wire_progress_schema(messages, *, owner=True):
    header = '\nJSON Schema: ' if owner else '\n严格按 JSON Schema 只返回一个 JSON 对象：'
    encoded = messages[0]['content'].split(header, 1)[1]
    schema, trailing = json.JSONDecoder().raw_decode(encoded)
    if owner:
        assert not encoded[trailing:].strip()

    def resolve(node):
        if '$ref' in node:
            assert node['$ref'].startswith('#/$defs/')
            return schema['$defs'][node['$ref'].removeprefix('#/$defs/')]
        return node

    def actions(node):
        node = resolve(node)
        if 'task_progress' in node.get('properties', {}):
            yield resolve(node['properties']['task_progress'])
        for key in ('oneOf', 'anyOf'):
            for branch in node.get(key, []):
                yield from actions(branch)

    progress, = actions(schema)
    assert set(progress['properties']) == {'summary', 'evidence_refs', 'unresolved', 'next_action', 'wait_for'}
    assert progress['additionalProperties'] is False
    return progress


def _run_lifecycle(e, monkeypatch, *, restart=False, waiting=False, specialist_progress=False):
    root = e.ws.root
    monkeypatch.setattr(api, 'WORKSPACE_ROOT', root)
    monkeypatch.setattr(api, 'configured_route', lambda: ROUTE)
    monkeypatch.setattr(transport.model_channel, 'configured_route', lambda: ROUTE)
    monkeypatch.setattr(worker, 'configured_route', lambda: ROUTE)
    project = e.f.create('银行板块拉升时，大科技是否同步走弱，可能是资金腾挪吗？', commit(e)['dataset_id'])
    ResearchChain(e.ws).create(project, TEAM_OBSERVATION_LIMITS, confirmed_by=getpass.getuser(),
        ttl_seconds=600, mode='live', team_authorization='a' * 64, role_design=True)
    calls, summary_inputs, assignment_contracts, progress_contracts = [], [], [], []
    data_packets = []

    def journal(version):
        path = root / ('team-review-' + version + '.sqlite')
        with sqlite3.connect(path.resolve().as_uri() + '?mode=ro', uri=True) as db:
            return [dict(binding=binding, **json.loads(body)) for binding, body in
                db.execute('SELECT binding,body FROM specialist_rounds ORDER BY rowid')]

    def applied_reviews(version):
        rows = journal(version)
        results = [row['event'] for row in rows if row.get('event', {}).get('op') == 'result'
            and row['event'].get('status') == 'accepted' and 'review_work' in row['event'].get('raw', {})]
        return [result for result in results if any(row.get('event', {}).get('op') == 'application'
            and row['event'].get('step_binding') == result['step_binding']
            and row['event'].get('application', {}).get('kind') == 'review_work' for row in rows)]

    def send(route, messages, output, *, before_send, build_messages, native_request=False):
        before_send()
        assert not native_request, 'This acceptance checks outer scheduling with data work only.'
        slot = build_messages.__self__.purpose.split(':')[1]
        body = json.loads(messages[1]['content'])
        stage = body['stage_origin']['stage'] if slot == 'owner_work' else None
        calls.append((slot, stage))
        if stage == 'lead':
            raw = dict(business_decision=dict(initial_answer='Synthetic catalogue checks can establish gaps only.',
                minimum_delivery='Document supplied metadata and limits without market calculations.',
                assignments=[dict(task_ref='initial_catalogue', role='data', goal='Identify supplied catalogue limits.',
                    completion_criteria='Evidence-backed limits; no observational or causal claim.',
                    refs=sorted(body['materials']), depends_on=[], method_delivery=None)]))
        elif slot == 'data':
            data_packets.append(body)
            if specialist_progress and len(data_packets) == 1:
                assignment = json.loads(json.loads(body['minimum_delivery'])['assignment'])
                assert assignment['progress_protocol'] == 'task_progress_v2'
                progress_schema = _wire_progress_schema(messages, owner=False)
                raw = dict(task_progress=dict(summary='Catalogue fields are checked. Next compare the availability limits to decide which provenance uncertainty must remain.',
                    evidence_refs=['dataset'], unresolved='Availability time still requires a separate boundary check.',
                    next_action='continue'))
                progress_contracts.append(dict(protocol=assignment['progress_protocol'], schema=progress_schema,
                    action=raw['task_progress']))
            else:
                if specialist_progress and len(data_packets) == 2:
                    assert progress_contracts[0]['action']['summary'] in json.dumps(body)
                raw = sample_reply('data', 'dataset')
                if len(data_packets) == (3 if specialist_progress else 2):
                    raw['limits'].append(dict(kind='quality', text='Availability time remains unknown in this fixture.',
                        refs=['dataset'], recheck='Confirm provenance before a formal plan.'))
        else:
            assert stage == 'summary', (slot, stage)
            evidence = body['current_business_request']['evidence']
            summary_inputs.append(evidence)
            if len(summary_inputs) == 1:
                first = answer(evidence, 'stop_round')
                raw = dict(review_work=dict(items=first['items'],
                    reason='Retain the actual catalogue limits; a separate provenance check is still needed.'))
            elif len(summary_inputs) == 2 and waiting:
                assert len(applied_reviews(body['version'])) == 1
                assert body['progress_protocol'] == 'task_progress_v2'
                progress_schema = _wire_progress_schema(messages)
                raw = dict(task_progress=dict(summary='The initial review is retained; no new evidence is available. Recheck at the declared time to decide whether another task is warranted.',
                    evidence_refs=['dataset'], unresolved='Availability remains unknown.', next_action='wait',
                    wait_for=dict(kind='due', at=(datetime.now(timezone.utc) + timedelta(hours=1)).isoformat(),
                        purpose='Check for new evidence without repeated polling calls.')))
                progress_contracts.append(dict(protocol=body['progress_protocol'], schema=progress_schema,
                    action=raw['task_progress']))
            elif len(summary_inputs) == 2:
                # A review written only in prose does not meet this condition.
                assert len(applied_reviews(body['version'])) == 1
                assert body['assignment_action_protocol'] == 'owner_assign_work_v2'
                wire_schema = json.loads(messages[0]['content'].rsplit('\nJSON Schema: ', 1)[1])
                assignment_schema = wire_schema['$defs']['AssignWork']
                assert set(assignment_schema['properties']) == {'reason', 'tasks', 'continuation'}
                assert assignment_schema['additionalProperties'] is False
                raw = dict(assign_work=dict(reason='The applied review identifies a specific remaining metadata gap.',
                    tasks=[dict(task_ref='check_provenance', role='data',
                        goal='Check whether availability is known; preserve the original limits.',
                        completion_criteria='Explicit provenance gap or evidenced resolution, without calculation.',
                        refs=sorted(body['materials']), depends_on=[item['task_id'] for item in evidence['items']],
                        method_delivery=None)]))
                assignment_contracts.append(dict(protocol=body['assignment_action_protocol'],
                    schema=assignment_schema, action=raw['assign_work']))
            else:
                assert len(summary_inputs) == 3, 'No repeated owner waiting or format-repair loop is expected.'
                assigned = set(evidence['owner_assignments'][-1]['task_ids'])
                successor, = [item for item in evidence['items'] if item['task_id'] in assigned]
                assert successor['state'] == 'returned' and successor['work_id']
                decision = answer(evidence, 'stop_round')
                decision['reason'] = 'Both actual data submissions were reviewed against the original mechanism question; no observations support a causal answer.'
                for item in decision['items']:
                    item.update(plan_readiness='blocked', delivery=dict(scope='required', status='blocked', work_id=item['work_id']))
                raw = dict(business_decision=decision)
        return dict(content=json.dumps(raw), finish_reason='stop', usage=None)

    monkeypatch.setattr(transport.model_channel, 'send_once', send)
    base = f'/api/v2/research-lab/projects/{project}/team-review'
    boundary, resumed = Event(), Event()
    boundary_snapshot = {}

    class CommittedBoundary(BaseException):
        pass

    if restart:
        original_receive = review._receive_owner_work
        original_consume = worker._consume_job

        def receive_then_pause(db, root_arg, project_arg, version, packet, raw, **kwargs):
            result = original_receive(db, root_arg, project_arg, version, packet, raw, **kwargs)
            if 'assign_work' in raw and not boundary.is_set():
                assert not db.in_transaction
                # This independent read proves visibility outside the production transaction.
                rows = journal(version)
                assignments = [row for row in rows if row.get('event', {}).get('op') == 'owner_tasks_assigned']
                assert len(assignments) == 1
                assignment = assignments[0]
                application = [row for row in rows if row.get('event', {}).get('op') == 'application'
                    and row['event'].get('application') == dict(kind='assign_work', binding=assignment['binding'])]
                assert len(application) == 1
                task_ids = [task['task_id'] for task in assignment['event']['assignments']]
                assert not any(row.get('event', {}).get('op') == 'dispatch'
                    and row['event'].get('task_id') in task_ids for row in rows)
                boundary_snapshot.update(assignment_binding=assignment['binding'], task_ids=task_ids,
                    calls=list(calls), committed_review_count=len(applied_reviews(version)))
                boundary.set()
                raise CommittedBoundary()
            return result

        def consume_with_boundary(*args, **kwargs):
            if boundary.is_set() and not resumed.is_set():
                return False
            try:
                return original_consume(*args, **kwargs)
            except CommittedBoundary:
                return False

        monkeypatch.setattr(review, '_receive_owner_work', receive_then_pause)
        monkeypatch.setattr(worker, '_consume_job', consume_with_boundary)

    async def poll(*, pause=False):
        deadline = monotonic() + 90
        while monotonic() < deadline:
            job, = worker.jobs(root, project)
            if pause and boundary.is_set():
                return job
            if job.state in ('completed', 'blocked', 'needs_reconciliation') or waiting and job.state == 'waiting':
                return job
            await asyncio.sleep(.05)
        raise AssertionError((job.model_dump(), calls))

    async def run():
        app = create_app()
        async with app.router.lifespan_context(app):
            async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url='http://127.0.0.1') as client:
                response = await client.get(base)
                assert response.status_code == 200, response.text
                version = response.json()['review_version']
                response = await client.post(base + '/jobs', json=dict(review_version=version, allow_role_projection=True))
                assert response.status_code == 202, response.text
                job = await poll(pause=restart)
                if restart:
                    assert boundary.is_set() and len(boundary_snapshot['task_ids']) == 1
                    assert boundary_snapshot['committed_review_count'] == 1
                    assert sum(slot == 'data' for slot, _ in calls) == 1
                    await asyncio.sleep(.2)
                    assert calls == boundary_snapshot['calls']
                else:
                    await verify(client, version, job)
        if restart:
            # A fresh normal lifecycle consumes the original persisted work.
            # No enqueue, direct consume or manual state mutation is performed.
            resumed.set()
            fresh = create_app()
            async with fresh.router.lifespan_context(fresh):
                async with httpx.AsyncClient(transport=httpx.ASGITransport(app=fresh), base_url='http://127.0.0.1') as client:
                    job = await poll()
                    await verify(client, version, job)
                    rows = journal(version)
                    assignment, = [row for row in rows if row.get('event', {}).get('op') == 'owner_tasks_assigned']
                    assert assignment['binding'] == boundary_snapshot['assignment_binding']
                    dispatched = [row for row in rows if row.get('event', {}).get('op') == 'dispatch'
                        and row['event'].get('task_id') in boundary_snapshot['task_ids']]
                    assert len(dispatched) == 1

    async def verify(client, version, job):
        if waiting:
            assert job.state == 'waiting' and job.reason == 'owner_work_input_wait', (job.model_dump(), calls)
            assert len(applied_reviews(version)) == 1
            assert calls == [('owner_work', 'lead'), ('data', None), ('owner_work', 'summary'), ('owner_work', 'summary')]
            before = list(calls)
            await asyncio.sleep(.3)
            assert calls == before
            current, = worker.jobs(root, project)
            assert current.state == 'waiting' and current.decision is None
            contract, = progress_contracts
            assert not {'approach', 'decision_use'} & set(contract['action'])
            progress, = [row['event'] for row in journal(version)
                if row.get('event', {}).get('op') == 'result'
                and row['event'].get('status') == 'accepted'
                and 'task_progress' in row['event'].get('raw', {})]
            assert progress['raw']['task_progress'] == contract['action']
        else:
            assert job.state == 'completed', (job.model_dump(), calls)
            assert job.decision['action'] == 'round_stopped'
            assert not job.decision['closed'] and not job.decision['authorized_to_execute']
            assert job.plan is None
            expected = [('owner_work', 'lead'), ('data', None)]
            if specialist_progress:
                expected.append(('data', None))
            expected.extend([('owner_work', 'summary'), ('owner_work', 'summary'), ('data', None), ('owner_work', 'summary')])
            assert calls == expected
            assert len(applied_reviews(version)) == 1
            assert len(job.decision['branches']) == 2
            assert all(item['outcome'] == 'adopt' and item['work_id'] for item in job.decision['branches'].values())
            contract, = assignment_contracts
            assert set(contract['action']) == {'reason', 'tasks'}
            successor, = contract['action']['tasks']
            assert successor['goal'] and successor['completion_criteria'] and successor['depends_on']
            assignment, = [row['event'] for row in journal(version)
                if row.get('event', {}).get('op') == 'owner_tasks_assigned']
            assert assignment['assignment_action_protocol'] == contract['protocol']
            assert not {'approach', 'decision_use'} & set(assignment['decision'])
            if specialist_progress:
                rows = journal(version)
                checkpoint, = [row['event'] for row in rows if row.get('event', {}).get('op') == 'checkpoint']
                assert checkpoint['progress_protocol'] == 'task_progress_v2'
                assert checkpoint['progress'] == dict(progress_contracts[0]['action'], wait_for=None)
                dispatches = [row['event'] for row in rows if row.get('event', {}).get('op') == 'dispatch'
                    and row['event']['task_id'] == checkpoint['task_id']]
                assert len(dispatches) == 2
                assert dispatches[0]['request']['binding'] == checkpoint['binding']
                assert dispatches[1]['request']['binding'] != checkpoint['binding']
                assert checkpoint['progress_binding'] in json.dumps(dispatches[1])
                collected, = [row['event'] for row in rows if row.get('event', {}).get('op') == 'collect'
                    and row['event']['task_id'] == checkpoint['task_id']]
                assert collected['work_id'] and not collected['error']
            before = list(calls)
            duplicate = await client.post(base + '/jobs', json=dict(review_version=version, allow_role_projection=True))
            assert duplicate.json()['job_id'] == job.job_id
            await asyncio.sleep(.2)
            assert calls == before
            stopped, = worker.jobs(root, project)
            assert stopped.state == 'completed' and stopped.decision == job.decision
        with e.ws.connection(readonly=True) as db:
            assert db.execute('SELECT count(*) FROM flow_v2_approvals').fetchone()[0] == 0
            assert db.execute('SELECT count(*) FROM flow_v2_starts').fetchone()[0] == 0
        (root / 'outer-lifecycle-proof.json').write_text(json.dumps(dict(
            kind='fixed_provider_outer_lifecycle', job=job.model_dump(), calls=calls,
            applied_intermediate_reviews=len(applied_reviews(version)), actual_official_model_calls=0,
            restart_after_committed_assignment=restart, explicit_wait=waiting, boundary=boundary_snapshot,
            assignment_contracts=assignment_contracts,
            progress_contracts=progress_contracts,
            specialist_progress=specialist_progress,
            formal_approvals=0, formal_starts=0, research_answer_verified=False),
            ensure_ascii=False, indent=2), encoding='utf-8')

    try:
        asyncio.run(run())
    finally:
        (root / 'outer-lifecycle-observation.json').write_text(json.dumps(dict(calls=calls,
            jobs=[job.model_dump() for job in worker.jobs(root, project)]),
            ensure_ascii=False, indent=2), encoding='utf-8')


def test_resident_applies_review_then_dispatches_and_reviews_successor(e, monkeypatch):
    _run_lifecycle(e, monkeypatch)


def test_restart_consumes_committed_successor_without_reapplying_decision(e, monkeypatch):
    _run_lifecycle(e, monkeypatch, restart=True)


def test_owner_explicit_wait_persists_without_polling_model(e, monkeypatch):
    _run_lifecycle(e, monkeypatch, waiting=True)


def test_specialist_simple_progress_continues_original_task_and_reaches_owner_review(e, monkeypatch):
    _run_lifecycle(e, monkeypatch, specialist_progress=True)
