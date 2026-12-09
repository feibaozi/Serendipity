"""A successful history-cache hit never supplies current permission to send."""
import asyncio
from copy import deepcopy
import getpass
import json
import sqlite3
from time import monotonic
from types import SimpleNamespace

import httpx
import pytest

from app.api import research_lab as api, research_role_transport as transport, research_team_worker as worker
from app.main import create_app
from app.research_lab import chain_budget, model_access, team_dispatch_summary as summary
from test_research_lab_dialogue_u2 import env, ROUTE
from test_team_dispatch import sample_reply
from test_team_dispatch_summary import answer


@pytest.mark.parametrize('permission', ['valid', 'missing', 'revoked', 'expired'])
@pytest.mark.parametrize('queued_before_lifespan', [False, True])
def test_warm_issued_history_keeps_current_send_permission_and_original_ticket(
        env, monkeypatch, permission, queued_before_lifespan):
    root = env.ws.root
    project = env.f.create('银行与科技盘中联动：先核对资料覆盖限制。', env.d['dataset_id'])
    chain_budget.ResearchChain(env.ws).create(project, chain_budget.TEAM_OBSERVATION_LIMITS,
        confirmed_by=getpass.getuser(), ttl_seconds=600, mode='live', team_authorization='a' * 64, role_design=True)
    monkeypatch.setattr(transport.model_channel, 'configured_route', lambda: ROUTE)
    monkeypatch.setattr(worker, 'configured_route', lambda: ROUTE)
    sent, guards, full_proofs, cache_hits = [], [], [], []
    sending_summary = False
    actual_proof, actual_guard = summary._issued_proof, model_access.ModelAccess._before_send

    def proof(*args, **kwargs):
        full_proofs.append(args[2]['binding'])
        return actual_proof(*args, **kwargs)

    def guard(access, grant):
        if sending_summary:
            guards.append(grant['grant_id'])
            if permission == 'revoked':
                access.revoke(grant['grant_id'])
            elif permission == 'missing':
                with access.workspace.connection() as db:
                    db.execute('delete from model_grants where grant_id=?', (grant['grant_id'],))
            elif permission == 'expired':
                monkeypatch.setattr(model_access, 'time', SimpleNamespace(time=lambda: grant['expires_at'] + 1))
        return actual_guard(access, grant)

    monkeypatch.setattr(summary, '_issued_proof', proof)
    monkeypatch.setattr(model_access.ModelAccess, '_before_send', guard)

    def send(route, messages, output, *, before_send, build_messages):
        nonlocal sending_summary
        slot = build_messages.__self__.purpose.split(':')[1]
        body = json.loads(messages[1]['content'])
        stage = body['stage_origin']['stage'] if slot == 'owner_work' else None
        if stage == 'summary':
            version = body['version']
            path = worker.review.context(root, project)[3]
            with sqlite3.connect(path) as db:
                db.execute('BEGIN')
                issued = body['current_business_request']['issued_binding']
                with summary.proof_scope(db):
                    before = len(full_proofs)
                    first = summary.require_issued(db, version, issued)
                    assert summary.require_issued(db, version, issued) == first
                    assert len(full_proofs) == before + 1
                    cache_hits.append(issued)
                    sending_summary = True
                    before_send()
        else:
            before_send()
        sent.append([slot, stage])
        if stage == 'lead':
            raw = dict(business_decision=dict(initial_answer='先核资料范围。', minimum_delivery='交覆盖限制。',
                assignments=[dict(task_ref='scope', role='data', goal='核资料边界。', completion_criteria='保留依据及缺项。',
                    refs=sorted(body['materials']), depends_on=[], method_delivery=None)]))
        elif stage == 'summary':
            raw = dict(business_decision=answer(body['current_business_request']['evidence'], 'wait_material'))
        else:
            assert slot == 'data'
            raw = sample_reply('data', 'dataset')
        return dict(content=json.dumps(raw), finish_reason='stop', usage=None)

    monkeypatch.setattr(transport.model_channel, 'send_once', send)
    app = create_app()
    app.dependency_overrides[api.require_local_operator] = lambda: None

    async def run():
        base = f'/api/v2/research-lab/projects/{project}/team-review'
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url='http://127.0.0.1') as client:
            version = (await client.get(base)).json()['review_version']
            if queued_before_lifespan:
                response = await client.post(base + '/jobs', json=dict(
                    review_version=version, allow_role_projection=True))
                assert response.status_code == 202
                queued, = worker.jobs(root, project)
                assert queued.state == 'queued'
        async with app.router.lifespan_context(app):
            async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url='http://127.0.0.1') as client:
                if not queued_before_lifespan:
                    assert (await client.post(base + '/jobs', json=dict(
                        review_version=version, allow_role_projection=True))).status_code == 202
            deadline = monotonic() + 45
            while monotonic() < deadline:
                job, = worker.jobs(root, project)
                if job.state in ('completed', 'blocked', 'needs_reconciliation'):
                    break
                await asyncio.sleep(.05)
            assert len(cache_hits) == 1 and len(guards) == 1
            expected_state = dict(valid='completed', missing='blocked', revoked='needs_reconciliation',
                                  expired='needs_reconciliation')[permission]
            assert job.state == expected_state
            if permission == 'missing':
                assert job.reason == 'owner_work_transport_unavailable'
            assert sent == [['owner_work', 'lead'], ['data', None]] + ([['owner_work', 'summary']] if permission == 'valid' else [])
            before_sent = deepcopy(sent)
            with env.ws.connection(readonly=True) as db:
                receipts = list(db.execute('select request_key,result from model_receipts order by rowid'))
            assert len(receipts) == 3
            assert json.loads(receipts[-1][1])['status'] == ('returned' if permission == 'valid' else 'unknown')
            async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url='http://127.0.0.1') as client:
                read = await client.get(base)
                assert read.status_code == 200
                assert (await client.post(base + '/jobs', json=dict(review_version=version,
                    allow_role_projection=True))).json()['job_id'] == job.job_id
            assert sent == before_sent
            with env.ws.connection(readonly=True) as db:
                assert list(db.execute('select request_key,result from model_receipts order by rowid')) == receipts
                for table in ('flow_v2_approvals', 'flow_v2_starts'):
                    assert db.execute('select count(*) from ' + table).fetchone()[0] == 0
            report = dict(kind='fixed_current_cache_send_boundary', permission=permission, sent=sent,
                          guarded_grants=guards, warmed_issued=cache_hits, job=job.model_dump(),
                          original_ticket=receipts[-1][0], original_status=json.loads(receipts[-1][1])['status'],
                          actual_official_calls=0, formal_approvals=0, formal_starts=0)
            (root / 'issued-cache-send-proof.json').write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding='utf-8')

    asyncio.run(run())
