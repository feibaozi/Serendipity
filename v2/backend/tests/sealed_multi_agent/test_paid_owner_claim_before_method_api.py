"""Fixed operator-attested local-denial recovery through normal resident HTTP.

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


def test_paid_claim_is_received_before_pending_method_and_next_summary(env, monkeypatch):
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
                    for role in ('data', 'custodian')]))
        elif stage == 'summary':
            evidence = body['current_business_request']['evidence']
            if not evidence.get('owner_assignments'):
                raw = dict(assign_work=dict(reason='Candidate method remains an independent task.',
                    approach='Ask the method specialist to review the candidate.', decision_use='Review the returned candidate.',
                    tasks=[dict(task_ref='candidate-method', role='method', goal='Review a candidate method.',
                        completion_criteria='Return the design boundary.', refs=sorted(body['materials']),
                        depends_on=[item['task_id'] for item in evidence['items']], method_delivery='candidate')]))
                raw['assign_work']['continuation'] = dict(summary='Candidate task assigned.',
                    evidence_refs=sorted(body['materials']), unresolved='Await the method candidate.',
                    approach='Review the returned candidate.', decision_use='Decide the next plan action.',
                    next_action='continue', wait_for=None)
            else:
                raw = dict(business_decision=answer(evidence, 'stop_round'))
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
    base = f'/api/v2/research-lab/projects/{project}/team-review'

    async def until(predicate):
        deadline = monotonic() + 180
        while monotonic() < deadline:
            job, = worker.jobs(root, project)
            if predicate(job):
                return job
            if job.state == 'blocked' or (job.state == 'needs_reconciliation'
                    and job.reason in ('ValueError', 'OperationalError', 'AssertionError')):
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
        assert len(calls) == 4, calls
        journal = worker.review.context(root, project)[3]
        with closing(sqlite3.connect(journal)) as db:
            state = dispatch.status(db, version)
            method, = [task for task in state['tasks'].values() if task['role'] == 'method']
            assert method['state'] == 'dispatched'
            task_id = method['task_id']
            old_request = dispatch._sent(dispatch._history(db, version), task_id)['request']
            frozen_journal = list(db.execute('SELECT subject,seq,binding,body FROM specialist_rounds ORDER BY rowid'))
            head = state['head']
        # Reproduce an old paid claim whose client exited before receive.
        # Only the claim construction and send guard use the frozen pre-readiness rules.
        from app.research_lab import team_owner_work as owner, team_summary_work as summary_work
        with monkeypatch.context() as legacy:
            require = summary_work.require_business_request
            legacy.setattr(summary_work, 'ready', lambda *_: True)
            legacy.setattr(summary_work, 'require_business_request',
                lambda db, version, origin, packet, *, current:
                    require(db, version, origin, packet, current=False))
            with closing(sqlite3.connect(journal)) as db, db:
                record, = [item for item in owner.records(db, version) if item['stage_origin']['stage'] == 'summary']
                paid_claim = owner.prepare(db, version, record['owner_work_id'])
            provider = transport._Provider(root, project, version, first.chain_id, getpass.getuser(), deepcopy(ROUTE), True)
            paid_raw = provider.owner_work(paid_claim, owner.ticket(paid_claim))
        assert len(calls) == 5
        with closing(sqlite3.connect(journal)) as db:
            assert owner.replay(db, version, record['owner_work_id'])['state'] == 'claimed'
            head = dispatch.status(db, version)['head']
            frozen_journal = list(db.execute('SELECT subject,seq,binding,body FROM specialist_rounds ORDER BY rowid'))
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
            assert len(calls) == 5
            response = await client.post(base + '/transport-reconciliation', json=payload)
            assert response.status_code == 201, response.text
            submitted = response.json()
            assert (await client.post(base + '/transport-reconciliation', json=payload)).json() == submitted
            assert len(calls) == 5
        async with app.router.lifespan_context(app):
            final = await until(lambda job: job.state == 'completed')
            assert final.job_id == first.job_id and final.review_version == version
            async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url='http://127.0.0.1') as client:
                public = (await client.get(base)).json()
                assert public['summary_receipt'] == final.decision['summary_receipt']
                assert (await client.post(base + '/transport-reconciliation', json=payload)).json() == submitted
                await client.get(base)
            assert len(calls) == 7, calls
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
        assert new_request['task_id'] == old_request['task_id']
        assert new_request['binding'] != old_request['binding']
        assert transport.task_ticket(project, version, new_request) != original_ticket
        assert len(accepted_method_wires) == 1
        with closing(sqlite3.connect(journal)) as db:
            historical = owner.require_known_result(db, version, paid_claim['owner_work_id'], paid_claim['binding'])
            assert historical['raw'] == paid_raw
            assert historical['status'] == 'rejected'
        assert calls[-2:] == [['method', None], ['owner_work', 'summary']]
        assert calls.count(['owner_work', 'summary']) == 3
        (root / 'transport-reconciliation-resident-proof.json').write_text(json.dumps(dict(
            kind='fixed_operator_attested_normal_resident_technical_continuation', first=first.model_dump(),
            final=final.model_dump(), original_ticket=original_ticket, submitted=submitted, denied=denied,
            calls=calls, old_request_binding=old_request['binding'], new_request_binding=new_request['binding'],
            accepted_method_wires=accepted_method_wires, public=public,
            old_receipts_grants_and_journal_prefix_unchanged=True, manual_operator_attestation=True,
            legacy_wire_constructed_in_fixture=True, paid_claim_constructed_in_fixture=True,
            paid_claim_received_without_resend=True, actual_official_model_calls=0,
            formal_approvals=0, formal_starts=0, research_choices='fixed_engineering_only'),
            ensure_ascii=False, indent=2), encoding='utf-8')

    try:
        asyncio.run(run())
    finally:
        (root / 'transport-reconciliation-resident-observation.json').write_text(json.dumps(dict(
            calls=calls, local_rejections=len(rejected_wires), accepted_methods=len(accepted_method_wires),
            jobs=[job.model_dump() for job in worker.jobs(root, project)]), ensure_ascii=False, indent=2), encoding='utf-8')
