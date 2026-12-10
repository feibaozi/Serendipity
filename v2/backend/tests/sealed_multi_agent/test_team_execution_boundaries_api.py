"""Normal-entry operational blockage stays separate from paid role rejection."""
import asyncio
from copy import deepcopy
import getpass
import json
import sqlite3
from threading import Event
from time import monotonic

import httpx

from app.api import research_lab as api, research_role_transport as transport, research_team_worker as worker
from app.main import create_app
from app.research_lab import team_dispatch as dispatch, team_rejection as rejection, team_workspace as workspace
from app.research_lab.chain_budget import ResearchChain, TEAM_OBSERVATION_LIMITS
from test_research_lab_data_registration import commit, e
from test_research_lab_dialogue_u2 import ROUTE, env, quote, grant, invoke
from test_team_dispatch import sample_reply
from test_team_dispatch_summary import answer


def _confirmed_project(e):
    created = e.client.post('/projects', json=dict(original_text=e.p['original_text'], dataset_id=e.d['dataset_id']))
    assert created.status_code == 200, created.text
    project = created.json()['project_id']
    result = invoke(e, project, grant(e, project, quote(e, project)))
    assert result.status_code == 200, result.text
    aligned = e.client.get(f'/projects/{project}/intent-alignment')
    assert aligned.status_code == 200, aligned.text
    confirmed = e.client.post(f'/projects/{project}/intent-confirmations', json=dict(
        expected_epoch=0, **aligned.json()['proposal'], minimum_delivery='Preserve source limits without calculation.',
        confirm_intent=True))
    assert confirmed.status_code == 200, confirmed.text
    return project


def test_binding_block_preserves_unsent_claim_and_independent_work_until_normal_recheck(env, monkeypatch):
    e = env
    root = e.ws.root
    monkeypatch.setattr(api, 'WORKSPACE_ROOT', root)
    monkeypatch.setattr(api, 'configured_route', lambda: ROUTE)
    monkeypatch.setattr(transport.model_channel, 'configured_route', lambda: ROUTE)
    monkeypatch.setattr(worker, 'configured_route', lambda: ROUTE)
    project = _confirmed_project(e)
    ResearchChain(e.ws).create(project, TEAM_OBSERVATION_LIMITS, confirmed_by=getpass.getuser(),
        ttl_seconds=600, mode='live', team_authorization='a' * 64, role_design=True)
    fault = Event()
    fault.set()
    blocked = Event()
    calls, real_guard_errors = [], []
    guard = transport._verify_owner_assigned_origin

    def binding_guard(db, selected_root, selected_project, version, chain, sent, **kwargs):
        if sent['role'] == 'data' and fault.is_set():
            # Inject only a wrong identity into the actual paid-owner source
            # verifier. Its normal exact-request guard must detect the fault.
            invalid = deepcopy(sent)
            invalid['request']['binding'] = 'f' * 64
            try:
                guard(db, selected_root, selected_project, version, chain, invalid, **kwargs)
            except ValueError as error:
                real_guard_errors.append(type(error).__name__)
                blocked.set()
                raise
            raise AssertionError('The actual source verifier accepted an invalid request binding.')
        return guard(db, selected_root, selected_project, version, chain, sent, **kwargs)

    monkeypatch.setattr(transport, '_verify_owner_assigned_origin', binding_guard)

    def journal():
        path, = root.glob('team-review-*.sqlite')
        with sqlite3.connect(path.resolve().as_uri() + '?mode=ro', uri=True) as db:
            return [dict(binding=binding, **json.loads(body)) for binding, body in
                db.execute('SELECT binding,body FROM specialist_rounds ORDER BY rowid')]

    def data_grants():
        with e.ws.connection(readonly=True) as db:
            return db.execute("SELECT count(*) FROM model_grants WHERE json_extract(document,'$.purpose')='precompute_team:data'").fetchone()[0]

    def send(route, messages, output, *, before_send, build_messages, native_request=False):
        assert not native_request
        before_send()
        slot = build_messages.__self__.purpose.split(':')[1]
        body = json.loads(messages[1]['content'])
        stage = body['stage_origin']['stage'] if slot == 'owner_work' else None
        calls.append([slot, stage])
        if stage == 'lead':
            raw = dict(business_decision=dict(initial_answer='Inspect independent catalogue and process limits first.',
                minimum_delivery=body['current_business_request']['minimum_delivery'], assignments=[dict(
                    task_ref=role, role=role, goal='Inspect ' + role + ' limits independently.',
                    completion_criteria='Source-bound statement without claiming observed market behaviour.',
                    refs=['dataset'], depends_on=[], method_delivery=None) for role in ('data', 'observer')]))
        elif slot in ('data', 'observer'):
            if slot == 'data':
                assert not fault.is_set(), 'Blocked data must not reach provider sending.'
            raw = sample_reply(slot, 'dataset')
        else:
            assert stage == 'summary', (slot, stage)
            assert not fault.is_set(), 'Platform binding errors must not manufacture a research summary.'
            evidence = body['current_business_request']['evidence']
            assert len(evidence['items']) == 2
            assert all(item['state'] == 'returned' and item['work_id'] for item in evidence['items'])
            raw = dict(business_decision=answer(evidence, 'stop_round'))
        return dict(content=json.dumps(raw), finish_reason='stop', usage=None)

    monkeypatch.setattr(transport.model_channel, 'send_once', send)
    app = create_app()
    base = f'/api/v2/research-lab/projects/{project}/team-review'

    async def wait_for(predicate):
        deadline = monotonic() + 90
        while monotonic() < deadline:
            if predicate():
                return
            await asyncio.sleep(.05)
        raise AssertionError(dict(calls=calls, jobs=[job.model_dump() for job in worker.jobs(root, project)]))

    async def run():
        async with app.router.lifespan_context(app):
            async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url='http://127.0.0.1') as client:
                initial = await client.get(base)
                assert initial.status_code == 200, initial.text
                version = initial.json()['review_version']
                queued = await client.post(base + '/jobs', json=dict(review_version=version, allow_role_projection=True))
                assert queued.status_code == 202, queued.text

                def independent_completed():
                    if not blocked.is_set():
                        return False
                    return any(row.get('event', {}).get('op') == 'collect'
                        and row['event'].get('role') == 'observer' and row['event'].get('work_id') for row in journal())

                await wait_for(independent_completed)
                await wait_for(lambda: worker.jobs(root, project)[0].state == 'waiting'
                    and worker.jobs(root, project)[0].reason == 'platform_execution_blocked')
                rows = journal()
                data_sent, = [row['event'] for row in rows if row.get('event', {}).get('op') == 'dispatch'
                    and row['event']['role'] == 'data']
                original_binding = data_sent['request']['binding']
                original_task = data_sent['task_id']
                assert data_grants() == 0
                assert not any(row.get('event', {}).get('op') == 'collect'
                    and row['event'].get('task_id') == original_task for row in rows)
                assert ['owner_work', 'summary'] not in calls
                assert ['data', None] not in calls
                await asyncio.sleep(.3)
                assert data_grants() == 0 and ['owner_work', 'summary'] not in calls
                blocked_panel = (await client.get(base)).json()
                diagnostics_response = await client.get(base + '/scheduling-diagnostics')
                assert diagnostics_response.status_code == 200, diagnostics_response.text
                diagnostics = diagnostics_response.json()
                diagnostic, = [item for item in diagnostics if item['source'] == 'execution:' + original_task]
                assert diagnostic['status'] == 'active'
                assert diagnostic['error_type'] == 'PlatformExecutionBlocked'
                assert diagnostic['category'] == 'platform_execution'
                assert diagnostic['rule'] == 'role_preflight_invalid'
                assert diagnostic['responsible'] == 'platform'
                assert diagnostic['resume_when'] == 'platform_evidence_valid'
                # After fixing the deterministic platform evidence, the same
                # resident must recover the original task without another POST.
                fault.clear()
                await wait_for(lambda: worker.jobs(root, project)[0].state == 'completed')
                final, = worker.jobs(root, project)
                assert final.decision['action'] == 'round_stopped'
                assert final.plan is None and not final.decision['closed'] and not final.decision['authorized_to_execute']
                rows = journal()
                dispatched = [row['event'] for row in rows if row.get('event', {}).get('op') == 'dispatch'
                    and row['event']['task_id'] == original_task]
                assert len(dispatched) == 1 and dispatched[0]['request']['binding'] == original_binding
                collected, = [row['event'] for row in rows if row.get('event', {}).get('op') == 'collect'
                    and row['event']['task_id'] == original_task]
                assert collected['error'] is None and collected['work_id']
                assert data_grants() == 1
                assert calls.count(['data', None]) == 1 and calls.count(['observer', None]) == 1
                assert calls.count(['owner_work', 'summary']) == 1
                assert all(item['outcome'] == 'adopt' for item in final.decision['branches'].values())
                resolved_response = await client.get(base + '/scheduling-diagnostics')
                assert resolved_response.status_code == 200, resolved_response.text
                resolved, = [item for item in resolved_response.json() if item['source'] == 'execution:' + original_task]
                assert resolved['status'] == 'resolved'
                with e.ws.connection(readonly=True) as db:
                    assert db.execute('SELECT count(*) FROM flow_v2_approvals').fetchone()[0] == 0
                    assert db.execute('SELECT count(*) FROM flow_v2_starts').fetchone()[0] == 0
                (root / 'execution-boundaries-proof.json').write_text(json.dumps(dict(
                    kind='fixed_provider_execution_boundaries', calls=calls, real_guard_errors=real_guard_errors,
                    blocked_panel=blocked_panel, blocked_diagnostic=diagnostic, resolved_diagnostic=resolved,
                    original_task=original_task, original_binding=original_binding,
                    final=final.model_dump(), data_grants_before_repair=0, data_grants_after_repair=data_grants(),
                    official_model_calls=0, formal_approvals=0, formal_starts=0), ensure_ascii=False, indent=2), encoding='utf-8')

    try:
        asyncio.run(run())
    finally:
        (root / 'execution-boundaries-observation.json').write_text(json.dumps(dict(calls=calls,
            real_guard_errors=real_guard_errors, jobs=[job.model_dump() for job in worker.jobs(root, project)]),
            ensure_ascii=False, indent=2), encoding='utf-8')


def test_paid_role_schema_error_returns_to_original_author_without_platform_diagnostic(e, monkeypatch):
    root = e.ws.root
    monkeypatch.setattr(api, 'WORKSPACE_ROOT', root)
    monkeypatch.setattr(api, 'configured_route', lambda: ROUTE)
    monkeypatch.setattr(transport.model_channel, 'configured_route', lambda: ROUTE)
    monkeypatch.setattr(worker, 'configured_route', lambda: ROUTE)
    project = e.f.create('短期涨得过多是否容易回调，跌得过深是否容易反弹？', commit(e)['dataset_id'])
    ResearchChain(e.ws).create(project, TEAM_OBSERVATION_LIMITS, confirmed_by=getpass.getuser(),
        ttl_seconds=600, mode='live', team_authorization='a' * 64, role_design=True)
    marker, wrong_refs = 'PAID_PRIVATE_OBSERVATION_NOT_FOR_REPAIR', 'PAID_PRIVATE_REFERENCE_NOT_FOR_REPAIR'
    bad = dict(observed=marker, refs=wrong_refs, limits=[])
    calls, repairs = [], []

    def send(route, messages, output, *, before_send, build_messages, native_request=False):
        assert not native_request
        before_send()
        slot = build_messages.__self__.purpose.split(':')[1]
        body = json.loads(messages[1]['content'])
        stage = body['stage_origin']['stage'] if slot == 'owner_work' else None
        calls.append([slot, stage])
        if stage == 'lead':
            raw = dict(business_decision=dict(initial_answer='Preserve metadata limits before making research claims.',
                minimum_delivery='Independent role notes without formal calculation.', assignments=[dict(
                    task_ref=role, role=role, goal='Check ' + role + ' scope independently.',
                    completion_criteria='Keep cited metadata limitations.', refs=['dataset'], depends_on=[],
                    method_delivery=None) for role in ('data', 'observer')]))
        elif slot == 'data':
            raw = deepcopy(bad)
        elif slot == 'observer':
            raw = sample_reply('observer', 'dataset')
        elif slot == 'repair_data':
            text = json.dumps(messages, ensure_ascii=False)
            assert marker not in text and wrong_refs not in text
            assert any('refs' in issue['path'] and issue['rule'] == 'schema_validation'
                for issue in body['safe_errors']['issues'])
            repairs.append(deepcopy(body))
            raw = sample_reply('data', 'dataset')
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
                initial = await client.get(base)
                assert initial.status_code == 200, initial.text
                version = initial.json()['review_version']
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
                assert calls.count(['data', None]) == calls.count(['repair_data', None]) == 1
                assert calls.count(['observer', None]) == calls.count(['owner_work', 'summary']) == 1
                assert len(repairs) == 1
                path = worker.review.context(root, project)[3]
                with sqlite3.connect(path.resolve().as_uri() + '?mode=ro', uri=True) as db:
                    state = dispatch.status(db, version)
                    data, = [task for task in state['tasks'].values() if task['role'] == 'data']
                    sent = dispatch._sent(dispatch._history(db, version), data['task_id'])
                    original_ticket = transport.task_ticket(project, version, sent['request'])
                    family = rejection.replay(db, version, 'primary', original_ticket)
                    assert family['status'] == 'accepted' and len(family['claims']) == 1
                    assert family['origin']['task_id'] == data['task_id']
                    assert family['origin']['request_binding'] == sent['request']['binding']
                    assert data['state'] == 'returned' and data['work_id']
                    failed, = [row['event'] for row in dispatch._history(db, version)
                        if row['event']['op'] == 'collect' and row['event']['task_id'] == data['task_id']]
                    assert failed['rejected_reply'] == bad and failed['error']
                diagnostics_response = await client.get(base + '/scheduling-diagnostics')
                assert diagnostics_response.status_code == 200, diagnostics_response.text
                diagnostics = diagnostics_response.json()
                assert not any(item['error_type'] == 'PlatformExecutionBlocked' for item in diagnostics)
                public = await client.get(base)
                assert public.status_code == 200 and marker not in public.text and wrong_refs not in public.text
                with e.ws.connection(readonly=True) as db:
                    receipts = [(json.loads(g)['purpose'], json.loads(r)) for g, r in db.execute(
                        'SELECT g.document,r.result FROM model_grants g JOIN model_receipts r USING(grant_id) ORDER BY r.rowid')]
                    original, = [result for purpose, result in receipts if purpose == 'precompute_team:data']
                    repaired, = [result for purpose, result in receipts if purpose == 'precompute_team:repair_data']
                    assert original['status'] == repaired['status'] == 'returned'
                    assert original['understanding'] == bad
                    assert db.execute('SELECT count(*) FROM flow_v2_approvals').fetchone()[0] == 0
                    assert db.execute('SELECT count(*) FROM flow_v2_starts').fetchone()[0] == 0
                (root / 'paid-role-rejection-proof.json').write_text(json.dumps(dict(
                    kind='fixed_paid_role_schema_repair', calls=calls, original_ticket=original_ticket,
                    original_task=data['task_id'], original_binding=sent['request']['binding'],
                    repair_status=family['status'], safe_errors=repairs[0]['safe_errors'],
                    diagnostics=diagnostics, original_paid_raw_preserved=True, final=job.model_dump(),
                    official_model_calls=0, formal_approvals=0, formal_starts=0), ensure_ascii=False, indent=2), encoding='utf-8')

    try:
        asyncio.run(run())
    finally:
        (root / 'paid-role-rejection-observation.json').write_text(json.dumps(dict(calls=calls,
            jobs=[job.model_dump() for job in worker.jobs(root, project)]),
            ensure_ascii=False, indent=2), encoding='utf-8')


def _run_paid_json_repair(e, monkeypatch, *, bad_slot):
    root = e.ws.root
    monkeypatch.setattr(api, 'WORKSPACE_ROOT', root)
    monkeypatch.setattr(api, 'configured_route', lambda: ROUTE)
    monkeypatch.setattr(transport.model_channel, 'configured_route', lambda: ROUTE)
    monkeypatch.setattr(worker, 'configured_route', lambda: ROUTE)
    project = e.f.create('短期涨得过多是否容易回调，跌得过深是否容易反弹？', commit(e)['dataset_id'])
    ResearchChain(e.ws).create(project, TEAM_OBSERVATION_LIMITS, confirmed_by=getpass.getuser(),
        ttl_seconds=600, mode='live', team_authorization='a' * 64, role_design=True)
    marker = 'private-format-marker-must-stay-in-ledger'
    invalid_json = '{"' + marker + '":'
    calls, owner_lead_packets, repair_packets = [], [], []
    fetched = {}
    sent_bad = False

    def send(route, messages, output, *, before_send, build_messages, native_request=False):
        nonlocal sent_bad
        assert not native_request
        before_send()
        slot = build_messages.__self__.purpose.split(':')[1]
        body = json.loads(messages[1]['content'])
        stage = body['stage_origin']['stage'] if slot == 'owner_work' else None
        calls.append([slot, stage])
        if slot == 'owner_work' and stage == 'lead':
            owner_lead_packets.append(deepcopy(body))
        should_fail = (bad_slot == 'owner_work' and slot == 'owner_work' and stage == 'lead'
            or bad_slot == 'data' and slot == 'data'
            or bad_slot == 'tool_data' and slot == 'tool_data')
        if slot == 'tool_data':
            receipt = json.loads(messages[-1]['content'])
            fetched.update(ref=receipt['source_ref'], result=receipt['local_tool_receipt'])
            assert fetched['result']['operation'] == 'material_lookup'
            assert fetched['result']['status'] == 'available' and fetched['result']['value']
        if should_fail and not sent_bad:
            sent_bad = True
            return dict(content=invalid_json, finish_reason='stop', usage=None)
        assert marker not in json.dumps(messages, ensure_ascii=False)
        if stage == 'lead':
            raw = dict(business_decision=dict(initial_answer='Catalogue and independent process notes first.',
                minimum_delivery='Preserve actual source limitations without formal execution.', assignments=[dict(
                    task_ref=role, role=role, goal='Check ' + role + ' source limits.',
                    completion_criteria='Cited limitations without market calculation.',
                    refs=['_question'] if bad_slot == 'tool_data' and role == 'data' else ['dataset'],
                    depends_on=[], method_delivery=None) for role in ('data', 'observer')]))
        elif slot == 'data' and bad_slot == 'tool_data':
            assert 'dataset' not in body['materials']
            raw = dict(tool_request=dict(op='material_lookup', ref='dataset'))
        elif slot in ('data', 'observer'):
            raw = sample_reply(slot, 'dataset')
        elif slot == 'repair_data':
            assert bad_slot in ('data', 'tool_data')
            repair_packets.append(deepcopy(body))
            assert any(issue['rule'] == 'provider_format_rejection' for issue in body['safe_errors']['issues'])
            raw = sample_reply('data', fetched['ref'] if bad_slot == 'tool_data' else 'dataset')
        else:
            assert stage == 'summary', (slot, stage)
            evidence = body['current_business_request']['evidence']
            assert all(item['state'] == 'returned' and item['work_id'] for item in evidence['items'])
            raw = dict(business_decision=answer(evidence, 'stop_round'))
        return dict(content=json.dumps(raw), finish_reason='stop', usage=None)

    monkeypatch.setattr(transport.model_channel, 'send_once', send)
    app = create_app()
    base = f'/api/v2/research-lab/projects/{project}/team-review'

    async def run():
        async with app.router.lifespan_context(app):
            async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url='http://127.0.0.1') as client:
                initial = await client.get(base)
                assert initial.status_code == 200, initial.text
                version = initial.json()['review_version']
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
                assert sent_bad and len(calls) == (6 if bad_slot == 'tool_data' else 5)
                if bad_slot == 'tool_data':
                    assert calls.count(['tool_data', None]) == 1 and fetched['ref'].startswith('tool:')
                assert calls.count(['observer', None]) == calls.count(['data', None]) == 1
                assert calls.count(['owner_work', 'summary']) == 1
                path = worker.review.context(root, project)[3]
                with sqlite3.connect(path.resolve().as_uri() + '?mode=ro', uri=True) as db:
                    local = [dict(binding=binding, **json.loads(body)) for binding, body in
                        db.execute('SELECT binding,body FROM specialist_rounds ORDER BY rowid')]
                    assert marker not in json.dumps(local, ensure_ascii=False)
                    format_rows = [row['event'] for row in local if row.get('event', {}).get('receipt_kind') == 'provider_format']
                    assert len(format_rows) == 1
                    retained = format_rows[0]
                    if bad_slot == 'owner_work':
                        assert len(owner_lead_packets) == 2 and not repair_packets
                        first, second = owner_lead_packets
                        assert first['owner_work_id'] == second['owner_work_id']
                        assert first['binding'] != second['binding']
                        assert retained['op'] == 'result' and retained['raw'] is None and retained['status'] == 'rejected'
                        assert retained['format_diagnostic']['provider_format_rejection']['slot'] == 'owner_work'
                    else:
                        assert len(owner_lead_packets) == len(repair_packets) == 1
                        assert calls.count(['repair_data', None]) == 1
                        state = dispatch.status(db, version)
                        data, = [task for task in state['tasks'].values() if task['role'] == 'data']
                        sent = dispatch._sent(dispatch._history(db, version), data['task_id'])
                        original_ticket = transport.task_ticket(project, version, sent['request'])
                        family = rejection.replay(db, version, 'primary', original_ticket)
                        assert family['status'] == 'accepted' and len(family['claims']) == 1
                        assert retained['op'] == 'collect' and retained['task_id'] == data['task_id']
                response = await client.get(base + '/scheduling-diagnostics')
                assert response.status_code == 200, response.text
                diagnostics = response.json()
                assert not any(item['error_type'] == 'PlatformExecutionBlocked' for item in diagnostics)
                public = await client.get(base)
                assert public.status_code == 200 and marker not in public.text
                with e.ws.connection(readonly=True) as db:
                    receipts = [json.loads(row[0]) for row in db.execute('SELECT result FROM model_receipts ORDER BY rowid')]
                    original, = [receipt for receipt in receipts if receipt['status'] == 'rejected']
                    assert original['transport_phase'] == 'provider_returned'
                    assert original['error_type'] == 'JSONDecodeError' and original['content'] == invalid_json
                    assert sum(receipt['status'] == 'returned' for receipt in receipts) == (5 if bad_slot == 'tool_data' else 4)
                    assert not any(receipt['status'] == 'unknown' for receipt in receipts)
                    assert db.execute('SELECT count(*) FROM flow_v2_approvals').fetchone()[0] == 0
                    assert db.execute('SELECT count(*) FROM flow_v2_starts').fetchone()[0] == 0
                (root / 'paid-json-repair-proof.json').write_text(json.dumps(dict(
                    kind='fixed_provider_paid_json_repair', bad_slot=bad_slot, calls=calls,
                    format_diagnostic=retained.get('format_diagnostic'), receipt_kind=retained['receipt_kind'],
                    original_status=original['status'], original_transport_phase=original['transport_phase'],
                    original_content_preserved=True, local_raw_excluded=True, diagnostics=diagnostics,
                    final=job.model_dump(), formal_approvals=0, formal_starts=0, official_model_calls=0),
                    ensure_ascii=False, indent=2), encoding='utf-8')

    try:
        asyncio.run(run())
    finally:
        (root / 'paid-json-repair-observation.json').write_text(json.dumps(dict(calls=calls,
            jobs=[job.model_dump() for job in worker.jobs(root, project)]),
            ensure_ascii=False, indent=2), encoding='utf-8')


def test_primary_paid_invalid_json_is_repaired_by_original_role(e, monkeypatch):
    _run_paid_json_repair(e, monkeypatch, bad_slot='data')


def test_owner_paid_invalid_json_is_repaired_in_original_work(e, monkeypatch):
    _run_paid_json_repair(e, monkeypatch, bad_slot='owner_work')


def test_paid_tool_data_invalid_json_is_repaired_by_original_role(e, monkeypatch):
    _run_paid_json_repair(e, monkeypatch, bad_slot='tool_data')


def _run_paid_storage_recovery(e, monkeypatch, *, native, tooling=False):
    root = e.ws.root
    monkeypatch.setattr(api, 'WORKSPACE_ROOT', root)
    monkeypatch.setattr(api, 'configured_route', lambda: ROUTE)
    monkeypatch.setattr(transport.model_channel, 'configured_route', lambda: ROUTE)
    monkeypatch.setattr(worker, 'configured_route', lambda: ROUTE)
    project = _confirmed_project(e)
    ResearchChain(e.ws).create(project, TEAM_OBSERVATION_LIMITS, confirmed_by=getpass.getuser(),
        ttl_seconds=600, mode='live', team_authorization='a' * 64, role_design=True)
    target_role = 'method' if native else 'data'
    calls, append_denials = [], []
    sdk_errors = []
    if native:
        sdk = worker.review._run_method_sdk
        def traced_sdk(*args, **kwargs):
            try:
                return sdk(*args, **kwargs)
            except Exception:
                import traceback
                sdk_errors.append(traceback.format_exc())
                raise
        monkeypatch.setattr(worker.review, '_run_method_sdk', traced_sdk)
    fetched = {}
    fault, retried = Event(), Event()
    fault.set()
    original_append = workspace._append

    def deny_work_insert(db, state, event):
        if event['op'] != 'work' or event['role'] != target_role or not fault.is_set():
            return original_append(db, state, event)
        producer = event['raw'].get('producer', {})
        expected_slot = 'method_harness' if native else 'tool_data' if tooling else 'repair_data'
        assert producer['slot'] == expected_slot, producer

        def authorize(action, table, column, database, origin):
            return sqlite3.SQLITE_DENY if action == sqlite3.SQLITE_INSERT and table == 'specialist_rounds' else sqlite3.SQLITE_OK

        db.set_authorizer(authorize)
        try:
            return original_append(db, state, event)
        except sqlite3.DatabaseError as error:
            append_denials.append(dict(error_type=type(error).__name__, target=event['target'],
                ticket=producer['ticket'], wire_hash=producer['wire_hash']))
            if len(append_denials) >= 2:
                retried.set()
            raise
        finally:
            db.set_authorizer(None)

    monkeypatch.setattr(workspace, '_append', deny_work_insert)

    def send(route, messages, output, *, before_send, build_messages, native_request=False):
        before_send()
        slot = build_messages.__self__.purpose.split(':')[1]
        wire = messages['messages'] if native_request else messages
        body = json.loads(wire[1]['content'])
        stage = body['stage_origin']['stage'] if slot == 'owner_work' else None
        calls.append([slot, stage])
        if stage == 'lead':
            raw = dict(business_decision=dict(initial_answer='Check task-owned candidate limits and independent process scope.',
                minimum_delivery=body['current_business_request']['minimum_delivery'], assignments=[dict(
                    task_ref=role, role=role, goal='Check ' + role + ' limits.',
                    completion_criteria='Keep cited uncertainty without claiming research results.',
                    refs=['_question'] if tooling and role == 'data' else ['dataset'],
                    depends_on=[], method_delivery='candidate' if role == 'method' else None)
                    for role in (target_role, 'observer')]))
        elif native_request:
            assert native and slot == 'method_harness'
            raw = sample_reply('method', 'dataset')
            raw.update(disposition='design', method_id=None, pilot=None, research_design=dict(
                evidence_refs=['dataset'], steps=['Read the supplied synthetic catalogue and record the method gap.'],
                output='Candidate design note only.', stop='No formal calculation before user approval.', execution=None))
            content = json.dumps(raw)
            return dict(content=content, tool_calls=[], provider_message=dict(role='assistant', content=content, tool_calls=[]),
                finish_reason='stop', usage=None)
        elif slot == 'data':
            assert not native
            if tooling:
                assert 'dataset' not in body['materials']
                raw = dict(tool_request=dict(op='material_lookup', ref='dataset'))
            else:
                raw = dict(observed=None, refs='not-an-array', limits=[])
        elif slot == 'tool_data':
            assert tooling
            receipt = json.loads(messages[-1]['content'])
            assert receipt['local_tool_receipt_ref'] == receipt['source_ref']
            fetched_result = body['materials'][receipt['source_ref']]
            fetched_result = json.loads(fetched_result) if isinstance(fetched_result, str) else fetched_result
            from app.research_lab.planning import seal
            assert seal(fetched_result) == receipt['result_hash']
            fetched.update(ref=receipt['source_ref'], result=fetched_result)
            assert fetched['result']['operation'] == 'material_lookup'
            assert fetched['result']['status'] == 'available' and fetched['result']['value']
            assert not fetched['result']['formal_execution_authorized']
            raw = sample_reply('data', fetched['ref'])
        elif slot == 'repair_data':
            assert not native
            raw = sample_reply('data', 'dataset')
        elif slot == 'observer':
            raw = sample_reply('observer', 'dataset')
        else:
            assert stage == 'summary' and not fault.is_set(), (slot, stage, calls)
            evidence = body['current_business_request']['evidence']
            assert all(item['state'] == 'returned' and item['work_id'] for item in evidence['items'])
            raw = dict(business_decision=answer(evidence, 'stop_round'))
        return dict(content=json.dumps(raw), finish_reason='stop', usage=None)

    monkeypatch.setattr(transport.model_channel, 'send_once', send)
    app = create_app()
    base = f'/api/v2/research-lab/projects/{project}/team-review'

    def current_state(version):
        path = worker.review.context(root, project)[3]
        with sqlite3.connect(path.resolve().as_uri() + '?mode=ro', uri=True) as db:
            state = dispatch.status(db, version)
            task, = [task for task in state['tasks'].values() if task['role'] == target_role]
            rows = dispatch._history(db, version)
            sent = dispatch._sent(rows, task['task_id'])
            ticket = transport.task_ticket(project, version, sent['request'])
            family = None if native or tooling else rejection.replay(db, version, 'primary', ticket)
            return task, sent, family, rows

    async def until(predicate):
        deadline = monotonic() + 90
        while monotonic() < deadline:
            assert not sdk_errors, sdk_errors[-1]
            if predicate():
                return
            await asyncio.sleep(.05)
        raise AssertionError(dict(calls=calls, append_denials=append_denials,
            jobs=[job.model_dump() for job in worker.jobs(root, project)]))

    async def run():
        async with app.router.lifespan_context(app):
            async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url='http://127.0.0.1') as client:
                initial = await client.get(base)
                assert initial.status_code == 200, initial.text
                version = initial.json()['review_version']
                queued = await client.post(base + '/jobs', json=dict(review_version=version, allow_role_projection=True))
                assert queued.status_code == 202, queued.text
                await until(retried.is_set)
                await until(lambda: worker.jobs(root, project)[0].reason == 'platform_execution_blocked')
                task, sent, family, rows = current_state(version)
                original_binding = sent['request']['binding']
                assert any(row['event']['op'] == 'collect' and row['event']['role'] == 'observer'
                    and row['event']['work_id'] for row in rows)
                assert ['owner_work', 'summary'] not in calls
                assert len({item['ticket'] for item in append_denials}) == 1
                assert len({item['wire_hash'] for item in append_denials}) == 1
                if native or tooling:
                    assert task['state'] == 'dispatched' and not task.get('work_id')
                    if native:
                        assert calls.count(['method_harness', None]) == 1
                    else:
                        assert calls.count(['data', None]) == calls.count(['tool_data', None]) == 1
                        assert fetched['ref'].startswith('tool:') and ['repair_data', None] not in calls
                    assert not any(row['event']['op'] == 'collect' and row['event']['task_id'] == task['task_id'] for row in rows)
                    repair_claim = None
                else:
                    assert task['state'] == 'failed' and family['status'] == 'claimed'
                    assert len(family['claims']) == 1 and family['result'] is None
                    assert calls.count(['data', None]) == calls.count(['repair_data', None]) == 1
                    repair_claim = deepcopy(family['claim'])
                    assert len([row for row in rows if row['event']['op'] == 'collect'
                        and row['event']['task_id'] == task['task_id']]) == 1
                before = list(calls)
                diagnostics = (await client.get(base + '/scheduling-diagnostics')).json()
                assert any(item['category'] == 'platform_execution' and item['status'] == 'active' for item in diagnostics)
                with e.ws.connection(readonly=True) as db:
                    paid_before = db.execute('SELECT grant_id,request_key,result,input_document FROM model_receipts ORDER BY rowid').fetchall()
                    assert all(json.loads(row[2])['status'] == 'returned' for row in paid_before)
                fault.clear()
                await until(lambda: worker.jobs(root, project)[0].state == 'completed')
                final, = worker.jobs(root, project)
                assert final.decision['action'] == 'round_stopped' and final.plan is None
                assert calls[:-1] == before and calls[-1] == ['owner_work', 'summary']
                current, actual_sent, repaired, current_rows = current_state(version)
                assert current['state'] == 'returned' and current['work_id']
                assert actual_sent['request']['binding'] == original_binding
                assert len([row for row in current_rows if row['event']['op'] == 'dispatch'
                    and row['event']['task_id'] == task['task_id']]) == 1
                if not native and not tooling:
                    assert repaired['status'] == 'accepted' and repaired['claim'] == repair_claim
                    assert len(repaired['claims']) == 1
                with e.ws.connection(readonly=True) as db:
                    paid_after = db.execute('SELECT grant_id,request_key,result,input_document FROM model_receipts ORDER BY rowid').fetchall()
                    assert paid_after[:len(paid_before)] == paid_before
                    assert len(paid_after) == len(paid_before) + 1
                    assert db.execute('SELECT count(*) FROM flow_v2_approvals').fetchone()[0] == 0
                    assert db.execute('SELECT count(*) FROM flow_v2_starts').fetchone()[0] == 0
                (root / 'paid-storage-recovery-proof.json').write_text(json.dumps(dict(
                    kind='fixed_provider_paid_storage_recovery', native=native, tooling=tooling,
                    calls=calls, append_denials=append_denials,
                    original_task=task['task_id'], original_binding=original_binding, original_paid_prefix_preserved=True,
                    repair_claim_preserved=not native and not tooling, fetched=fetched,
                    diagnostics=diagnostics, final=final.model_dump(),
                    formal_approvals=0, formal_starts=0, official_model_calls=0), ensure_ascii=False, indent=2), encoding='utf-8')

    try:
        asyncio.run(run())
    finally:
        (root / 'paid-storage-recovery-observation.json').write_text(json.dumps(dict(calls=calls, append_denials=append_denials,
            jobs=[job.model_dump() for job in worker.jobs(root, project)]),
            ensure_ascii=False, indent=2), encoding='utf-8')


def test_paid_native_completion_survives_repeated_local_store_failure(env, monkeypatch):
    _run_paid_storage_recovery(env, monkeypatch, native=True)


def test_paid_primary_repair_survives_repeated_local_store_failure(env, monkeypatch):
    _run_paid_storage_recovery(env, monkeypatch, native=False)


def test_paid_data_tool_completion_survives_repeated_local_store_failure(env, monkeypatch):
    _run_paid_storage_recovery(env, monkeypatch, native=False, tooling=True)
