"""Explicit technical job retry through the normal resident HTTP lifecycle.

The old wire is deliberately constructed with the historical encoder. All
research choices and the operator attestation are engineering fixture inputs.
"""
import asyncio
from contextlib import closing
from copy import deepcopy
import getpass
import json
import sqlite3
from time import monotonic

import httpx

from app.api import research_role_transport as transport, research_team_worker as worker
from app.main import create_app
from app.research_lab import role_opinion_projection as projection, team_dispatch as dispatch
from app.research_lab.chain_budget import ResearchChain, TEAM_OBSERVATION_LIMITS
from app.research_lab.planning import seal
from test_research_lab_dialogue_u2 import env, ROUTE
from test_team_dispatch import sample_reply
from test_team_dispatch_summary import answer


def test_explicit_job_retry_reuses_consumed_wake_and_original_receipts(env, monkeypatch):
    root = env.ws.root
    project = env.f.create('短期涨跌排序与后续变化如何比较？', env.d['dataset_id'])
    ResearchChain(env.ws).create(project, TEAM_OBSERVATION_LIMITS, confirmed_by=getpass.getuser(),
        ttl_seconds=1200, mode='live', team_authorization='a' * 64, role_design=True)
    monkeypatch.setattr(transport.model_channel, 'configured_route', lambda: deepcopy(ROUTE))
    monkeypatch.setattr(worker, 'configured_route', lambda: deepcopy(ROUTE))
    normal_projection = projection.method_inputs
    # Explicitly reproduce the frozen old wire; never call this a new encoder.
    monkeypatch.setattr(projection, 'method_inputs', lambda inputs: deepcopy(inputs))
    calls, rejected_wires, accepted_method_wires = [], [], []
    old_data = sample_reply('data', 'dataset')

    def sender(route, messages, output, *, before_send, build_messages):
        purpose = build_messages.__self__.purpose.split(':')[1]
        body = json.loads(messages[1]['content'])
        stage = body['stage_origin']['stage'] if purpose == 'owner_work' else None
        if purpose == 'method' and 'pending_data' in body:
            assert any(parent['reply'] == old_data for parent in body['pending_data'].values())
            rejected_wires.append(deepcopy(messages))
            raise ValueError('fixed local pre-send archive-reply rejection')
        before_send()
        calls.append([purpose, stage])
        if stage == 'lead':
            raw = dict(business_decision=dict(initial_answer='先取得材料盘点，再交候选方法。',
                minimum_delivery='候选方法与材料边界说明。', assignments=[dict(
                    task_ref=role, role=role, goal='交职责内候选设计边界。',
                    completion_criteria='引用材料并保留限制。', refs=sorted(body['materials']),
                    depends_on=['data', 'custodian'] if role == 'method' else [],
                    method_delivery='candidate' if role == 'method' else None)
                    for role in ('data', 'custodian', 'method')]))
        elif stage == 'summary':
            raw = dict(business_decision=answer(body['current_business_request']['evidence'], 'stop_round'))
        else:
            assert purpose in ('data', 'custodian', 'method')
            if purpose == 'method':
                assert body['projection_version'] == projection.VERSION
                assert 'pending_data' not in body
                accepted_method_wires.append(deepcopy(messages))
            raw = sample_reply(purpose, 'dataset')
        return dict(content=json.dumps(raw), finish_reason='stop', usage=None)

    monkeypatch.setattr(transport.model_channel, 'send_once', sender)
    app = create_app()
    retry_response = {}
    base = f'/api/v2/research-lab/projects/{project}/team-review'

    async def until(predicate):
        deadline = monotonic() + 180
        while monotonic() < deadline:
            job, = worker.jobs(root, project)
            if predicate(job):
                return job
            if job.state == 'blocked' or (job.state == 'needs_reconciliation' and job.reason == 'ValueError'):
                raise AssertionError((job.model_dump(), calls))
            await asyncio.sleep(.05)
        raise AssertionError(([job.model_dump() for job in worker.jobs(root, project)], calls))

    async def run():
        async with app.router.lifespan_context(app):
            async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url='http://127.0.0.1') as client:
                version = (await client.get(base)).json()['review_version']
                response = await client.post(base + '/jobs', json=dict(review_version=version, allow_role_projection=True))
                assert response.status_code == 202, response.text
            first = await until(lambda job: job.state in ('needs_reconciliation', 'blocked'))
        assert len(rejected_wires) == 1
        assert len(calls) == 3, calls
        journal = worker.review.context(root, project)[3]
        with closing(sqlite3.connect(journal)) as db:
            state = dispatch.status(db, version)
            method, = [task for task in state['tasks'].values() if task['role'] == 'method']
            assert method['state'] == 'dispatched'
            task_id = method['task_id']
            old_request = dispatch._sent(dispatch._history(db, version), task_id)['request']
            frozen_journal = list(db.execute('SELECT subject,seq,binding,body FROM specialist_rounds ORDER BY rowid'))
            head = state['head']
        original_ticket = transport.task_ticket(project, version, old_request)
        with env.ws.connection(readonly=True) as db:
            frozen_receipts = list(db.execute('SELECT grant_id,request_key,input_document,result FROM model_receipts ORDER BY rowid'))
            frozen_grants = list(db.execute('SELECT grant_id,document,revoked FROM model_grants ORDER BY rowid'))
            old_receipt, = [row for row in frozen_receipts if row[1] == original_ticket]
            frozen_chain = db.execute('SELECT document FROM research_chains WHERE chain_id=?', (first.chain_id,)).fetchone()[0]
        result = json.loads(old_receipt[3])
        assert result['status'] == 'unknown' and result['transport_phase'] == 'local_pre_send_rejected'
        assert result['error_type'] == 'ValueError' and result['elapsed_ms'] is None
        wire = json.loads(old_receipt[2])
        assert wire == rejected_wires[0]
        attestation = dict(kind='engineering_operator_attestation', operator=getpass.getuser(),
            confirmed_historical_local_rejection=True, original_ticket=original_ticket,
            wire_hash=seal(wire), wrapper_sha256=seal('fixed engineering sender wrapper'),
            proof_report_hash=seal(dict(fixture='fixed-local-denial', original_sender_calls=0, before_send_calls=0)),
            original_sender_calls=0, before_send_calls=0, observed_send_boundary=False,
            explanation='Fixed fixture operator reviewed the original wire and local exception before the sender boundary.')
        payload = dict(review_version=version, task_id=task_id, expected_head=head,
            original_ticket=original_ticket, grant_id=old_receipt[0], attestation=attestation)
        monkeypatch.setattr(projection, 'method_inputs', normal_projection)
        denied = []
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url='http://127.0.0.1') as client:
            for invalid in [dict(payload, expected_head='f' * 64), dict(payload, original_ticket='f' * 64),
                    dict(payload, attestation=dict(attestation, confirmed_historical_local_rejection=False)),
                    dict(payload, attestation={})]:
                response = await client.post(base + '/transport-reconciliation', json=invalid)
                assert response.status_code in (400, 409, 422), response.text
                denied.append(response.status_code)
            assert len(calls) == 3
            response = await client.post(base + '/transport-reconciliation', json=payload)
            assert response.status_code == 201, response.text
            submitted = response.json()
            assert (await client.post(base + '/transport-reconciliation', json=payload)).json() == submitted
            assert len(calls) == 3
        # Model the already-consumed notification from a failed earlier worker.
        original_row, = worker._rows(root, 'job_id=?', (first.job_id,))
        wake_tickets = list(worker._wake_tickets(root, original_row))
        assert wake_tickets
        with closing(sqlite3.connect(root / 'team-jobs.sqlite')) as queue, queue:
            queue.execute('CREATE TABLE IF NOT EXISTS receipt_wakes(job_id TEXT,ticket TEXT,PRIMARY KEY(job_id,ticket))')
            queue.executemany('INSERT OR IGNORE INTO receipt_wakes VALUES (?,?)',
                [(first.job_id, ticket) for ticket in wake_tickets])
            frozen_wakes = queue.execute('SELECT * FROM receipt_wakes ORDER BY rowid').fetchall()
        assert worker._wake(root) is False
        assert worker.jobs(root, project)[0].state == 'needs_reconciliation'
        before_retry = worker.jobs(root, project)[0]
        retry_payload = dict(review_version=version, expected_state_hash=seal(before_retry.model_dump()),
            request_id='7' * 64, reason='Engineering repair of the local source validator is verified; resume the same job.')
        retry_url = base + '/jobs/' + first.job_id + '/retry'
        with env.ws.connection(readonly=True) as ledger:
            before_intake = list(ledger.execute('SELECT * FROM model_receipts ORDER BY rowid'))
            before_grants = list(ledger.execute('SELECT * FROM model_grants ORDER BY rowid'))
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url='http://127.0.0.1') as client:
            for invalid in (dict(retry_payload, review_version='f' * 64),
                    dict(retry_payload, expected_state_hash='f' * 64)):
                response = await client.post(retry_url, json=invalid)
                assert response.status_code in (400, 409, 422), response.text
            with monkeypatch.context() as other:
                other.setattr(getpass, 'getuser', lambda: 'wrong-owner')
                assert (await client.post(retry_url, json=retry_payload)).status_code in (400, 403, 409)
            for invalid_state in ('waiting', 'blocked', 'queued', 'running', 'completed'):
                with closing(sqlite3.connect(root / 'team-jobs.sqlite')) as queue, queue:
                    queue.execute('UPDATE jobs SET state=? WHERE job_id=?', (invalid_state, first.job_id))
                invalid = dict(retry_payload, expected_state_hash=seal(worker.jobs(root, project)[0].model_dump()))
                assert (await client.post(retry_url, json=invalid)).status_code in (400, 409)
            with closing(sqlite3.connect(root / 'team-jobs.sqlite')) as queue, queue:
                queue.execute("UPDATE jobs SET state='needs_reconciliation' WHERE job_id=?", (first.job_id,))
        from threading import Event
        allow_consumer = Event()
        consumed_rows = []
        original_advance = worker._advance
        def await_client_exit(selected_root, row, **options):
            if row['job_id'] == first.job_id:
                assert row['state'] == 'running'
                assert row['stage'] == before_retry.stage
                consumed_rows.append(dict(state=row['state'], stage=row['stage'], job_id=row['job_id']))
                assert allow_consumer.wait(60), 'The engineering HTTP client did not release the resident'
            return original_advance(selected_root, row, **options)
        monkeypatch.setattr(worker, '_advance', await_client_exit)
        async with app.router.lifespan_context(app):
            async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url='http://127.0.0.1') as client:
                response = await client.post(retry_url, json=retry_payload)
                assert response.status_code == 202, response.text
                retry_response.update(response.json())
                assert retry_response['job_id'] == first.job_id and retry_response['state'] == 'running'
                assert (await client.post(retry_url, json=retry_payload)).json() == retry_response
                assert (await client.post(retry_url, json=dict(retry_payload, reason='Changed request'))).status_code in (400, 409)
            with env.ws.connection(readonly=True) as ledger:
                assert list(ledger.execute('SELECT * FROM model_receipts ORDER BY rowid')) == before_intake
                assert list(ledger.execute('SELECT * FROM model_grants ORDER BY rowid')) == before_grants
            assert len(calls) == 3
            allow_consumer.set()
            final = await until(lambda job: job.state == 'completed')
            assert final.job_id == first.job_id and final.review_version == version
            async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url='http://127.0.0.1') as client:
                public = (await client.get(base)).json()
                assert public['summary_receipt'] == final.decision['summary_receipt']
                assert (await client.post(base + '/transport-reconciliation', json=payload)).json() == submitted
                assert (await client.post(retry_url, json=retry_payload)).json() == retry_response
                assert worker.jobs(root, project)[0].state == 'completed'
                await client.get(base)
            assert len(calls) == 5, calls
            assert consumed_rows and all(row['state'] == 'running' and row['stage'] == before_retry.stage for row in consumed_rows)
        with closing(sqlite3.connect(journal)) as db:
            assert list(db.execute('SELECT subject,seq,binding,body FROM specialist_rounds ORDER BY rowid LIMIT ?',
                (len(frozen_journal),))) == frozen_journal
            task = dispatch.status(db, version)['tasks'][task_id]
            assert task['state'] == 'returned'
            new_request = dispatch._sent(dispatch._history(db, version), task_id)['request']
        with env.ws.connection(readonly=True) as db:
            assert list(db.execute('SELECT grant_id,request_key,input_document,result FROM model_receipts ORDER BY rowid LIMIT ?',
                (len(frozen_receipts),))) == frozen_receipts
            assert list(db.execute('SELECT grant_id,document,revoked FROM model_grants ORDER BY rowid LIMIT ?',
                (len(frozen_grants),))) == frozen_grants
            assert db.execute('SELECT document FROM research_chains WHERE chain_id=?', (first.chain_id,)).fetchone()[0] == frozen_chain
            assert db.execute('SELECT count(*) FROM flow_v2_approvals').fetchone()[0] == 0
            assert db.execute('SELECT count(*) FROM flow_v2_starts').fetchone()[0] == 0
        with closing(sqlite3.connect(root / 'team-jobs.sqlite')) as queue:
            assert queue.execute('SELECT * FROM receipt_wakes ORDER BY rowid').fetchall() == frozen_wakes
            assert queue.execute('SELECT count(*) FROM job_retry_requests').fetchone()[0] == 1
        assert new_request['task_id'] == old_request['task_id']
        assert new_request['binding'] != old_request['binding']
        assert transport.task_ticket(project, version, new_request) != original_ticket
        assert len(accepted_method_wires) == 1
        (root / 'job-retry-resident-proof.json').write_text(json.dumps(dict(
            kind='fixed_normal_explicit_engineering_job_retry', retry=retry_response, consumed_wakes_preserved=True,
            manual_engineering_recovery=True, resident_alive_during_retry=True, consumer_waited_for_client_exit=True,
            consumed_rows=consumed_rows, first=first.model_dump(),
            final=final.model_dump(), original_ticket=original_ticket, submitted=submitted, denied=denied,
            calls=calls, old_request_binding=old_request['binding'], new_request_binding=new_request['binding'],
            accepted_method_wires=accepted_method_wires, public=public,
            old_receipts_grants_and_journal_prefix_unchanged=True, manual_operator_attestation=True,
            legacy_wire_constructed_in_fixture=True, actual_official_model_calls=0,
            formal_approvals=0, formal_starts=0, research_choices='fixed_engineering_only'),
            ensure_ascii=False, indent=2), encoding='utf-8')

    try:
        asyncio.run(run())
    finally:
        (root / 'job-retry-resident-observation.json').write_text(json.dumps(dict(
            calls=calls, local_rejections=len(rejected_wires), accepted_methods=len(accepted_method_wires),
            jobs=[job.model_dump() for job in worker.jobs(root, project)]), ensure_ascii=False, indent=2), encoding='utf-8')
