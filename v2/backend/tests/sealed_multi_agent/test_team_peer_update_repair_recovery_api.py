"""Same-process recovery of the initial peer-update owner's independent repair ticket."""
import asyncio
from collections import Counter
from contextlib import closing
from copy import deepcopy
import getpass
import json
import sqlite3
from threading import Event
from time import monotonic

import httpx
import pytest

from app.api import research_lab as api, research_role_transport as transport, research_team_worker as worker
from app.main import create_app
from app.research_lab import project_closure, specialist_rounds, team_dispatch as dispatch
from app.research_lab import team_peer_update_review as local_review, team_rejection as rejection
from app.research_lab.chain_budget import ResearchChain, TEAM_OBSERVATION_LIMITS
from app.research_lab.planning import seal
from test_research_lab_dialogue_u2 import env, ROUTE
from test_team_dispatch import sample_reply
from test_team_dispatch_summary import answer


@pytest.mark.parametrize('fault', ['paid_before_intake', 'unknown'])
def test_peer_update_owner_repair_original_receipt_recovery_keeps_effective_lineage(env, monkeypatch, fault):
    root = env.ws.root
    project = env.f.create('银行与科技盘中联动：核目录口径与覆盖依据，已得成果逐项保留。', env.d['dataset_id'])
    ResearchChain(env.ws).create(project, TEAM_OBSERVATION_LIMITS, confirmed_by=getpass.getuser(),
        ttl_seconds=600, mode='live', team_authorization='8' * 64)
    monkeypatch.setattr(transport.model_channel, 'configured_route', lambda: ROUTE)
    monkeypatch.setattr(worker, 'configured_route', lambda: ROUTE)
    release_helper, helper_waiting, interrupted, parked = Event(), Event(), Event(), Event()
    calls, owner_calls, readbacks, summaries, identities = [], [], [], [], {}
    late = dict(status='supported', finding='目录只支持口径说明，实际覆盖仍需另有可核依据。', refs=['dataset'])
    bad_owner = dict(action='request_revision', reason='LOCAL_REJECTED_OWNER_REASON', focus='核晚到回信与旧稿覆盖限制。',
                     decision_use='决定原阶段意见需怎样更新。', refs=['LOCAL_UNAPPROVED_OWNER_REF'])
    fixed_owner = None

    def send(route, messages, output, *, before_send, build_messages):
        nonlocal fixed_owner
        before_send()
        slot = build_messages.__self__.purpose.split(':')[1]
        body = json.loads(messages[1]['content'])
        calls.append(slot)
        if slot == 'lead':
            raw = dict(initial_answer='资料与独立留存并行，覆盖问题向同事核查。', minimum_delivery='有据口径、覆盖限制与留存意见。',
                assignments=[dict(task_ref='scope', role='data', goal='核目录口径及覆盖依据。', completion_criteria='交出处和缺口。', refs=['dataset'], depends_on=[]),
                             dict(task_ref='archive', role='custodian', goal='独立核材料留存。', completion_criteria='保留材料及未核项。', refs=['dataset'], depends_on=[])])
        elif slot == 'custodian':
            raw = sample_reply('custodian', 'dataset')
        elif slot == 'data':
            current = json.loads(json.loads(body['minimum_delivery'])['assignment'])
            identities['parent'] = current['task_id']
            if calls.count('data') == 1:
                raw = dict(ask_role=dict(role='observer', question='目录能否证明实际覆盖？',
                    decision_use='决定当前交付应保留哪些覆盖限制。', refs=['dataset'], continuation=None))
            else:
                seen = current['peer_messages'][identities['request']]
                assert seen[0]['op'] == 'peer_failure'
                raw = sample_reply('data', 'dataset')
                if calls.count('data') == 2:
                    assert len(seen) == 1 and not release_helper.is_set()
                    raw['limits'][0]['text'] = '尚无同事有效回信；保留已审资料的口径与覆盖缺口。'
                else:
                    assert current['peer_revision']['repair_binding'] == identities['repair_binding']
                    assert seen[-1]['reply'] == late
                    raw['limits'][0].update(text='已核真实回信，仅支持目录口径；覆盖仍需独立依据。', refs=['peer:' + identities['request']])
        elif slot == 'observer':
            current = json.loads(json.loads(body['minimum_delivery'])['assignment'])
            identities.update(helper=current['task_id'], request=current['request_id'])
            raw = dict(status='supported', finding='LOCAL_REJECTED_HELPER_OPINION', refs=['LOCAL_UNAPPROVED_HELPER_REF'])
        elif slot == 'repair_observer':
            assert 'LOCAL_REJECTED_HELPER_OPINION' not in json.dumps(messages)
            helper_waiting.set()
            assert release_helper.wait(30)
            raw = deepcopy(late)
        elif slot == 'review_peer_update':
            owner_calls.append(body['phase'])
            assert body['source']['old_work_id'] == identities['old_work']
            if body['phase'] == 'initial':
                identities['owner_claim'] = body['binding']
                raw = deepcopy(bad_owner)
            else:
                raw = dict(action='accept_revision', reason='具体新稿已核真实回信并保留未知，接受本次局部修订。')
        elif slot == 'repair_peer_update_review':
            assert body['stage'] == 'peer_update_review' and body['request_binding'] == identities['owner_claim']
            assert body['evidence']['phase'] == 'initial'
            assert 'LOCAL_REJECTED_OWNER_REASON' not in json.dumps(messages) and 'LOCAL_UNAPPROVED_OWNER_REF' not in json.dumps(messages)
            identities['repair_binding'] = body['binding']
            if fault == 'unknown':
                raise OSError('Fixed unknown original initial peer-owner repair send')
            fixed_owner = dict(action='request_revision', reason='已纠正引用范围，仍须原作者核具体晚到意见。',
                focus='区分新回信支持的口径与仍未知的覆盖。', decision_use='决定哪些旧限制维持及怎样更新。',
                refs=[ref for ref in body['evidence']['materials'] if ref != '_question'])
            raw = deepcopy(fixed_owner)
        else:
            assert slot == 'summary'
            summaries.append(deepcopy(body['evidence']))
            raw = answer(body['evidence'], 'wait_material')
        return dict(content=json.dumps(raw), finish_reason='stop', usage=dict(prompt_tokens=10, completion_tokens=20))

    monkeypatch.setattr(transport.model_channel, 'send_once', send)
    repair = transport._Provider.repair_peer_update_review
    def after_paid(provider, packet, ticket):
        raw = repair(provider, packet, ticket)
        if provider.project == project and fault == 'paid_before_intake' and not interrupted.is_set():
            interrupted.set()
            raise worker.review.RoleReceiptPending('Fixed returned initial owner repair before local intake')
        return raw
    monkeypatch.setattr(transport._Provider, 'repair_peer_update_review', after_paid)
    known = transport._Provider.known_peer_update_repair
    def read_original(provider, packet, ticket):
        raw = known(provider, packet, ticket)
        if provider.project == project and provider.route is None:
            readbacks.append((ticket, raw is not None))
        return raw
    monkeypatch.setattr(transport._Provider, 'known_peer_update_repair', read_original)
    mark = worker._mark
    def track_park(work_root, row, state, *args, **kwargs):
        result = mark(work_root, row, state, *args, **kwargs)
        if row['project_id'] == project and state == 'needs_reconciliation':
            parked.set()
        return result
    monkeypatch.setattr(worker, '_mark', track_park)
    app = create_app()
    app.dependency_overrides[api.require_local_operator] = lambda: None
    url = f'/api/v2/research-lab/projects/{project}/team-review'
    async def request(method, suffix='', **kwargs):
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url='http://127.0.0.1') as client:
            return await client.request(method, url + suffix, **kwargs)

    def snapshot(version):
        with closing(sqlite3.connect(worker.review.context(root, project)[3])) as db:
            state = dispatch.status(db, version)
            return state, dispatch.ws.view(db, state['notebook'])

    async def run():
        async with app.router.lifespan_context(app):
            version = (await request('GET')).json()['review_version']
            submit = dict(review_version=version, allow_role_projection=True)
            assert (await request('POST', '/jobs', json=submit)).status_code == 202
            try:
                assert await asyncio.to_thread(helper_waiting.wait, 15), calls
                deadline = monotonic() + 15
                old = None
                while monotonic() < deadline:
                    state, notebook = snapshot(version)
                    parent = state['tasks'].get(identities.get('parent'))
                    independent = next((task for task in state['tasks'].values() if task['role'] == 'custodian'), None)
                    if parent and independent and parent['state'] == independent['state'] == 'returned':
                        identities['old_work'] = parent['work_id']
                        old = deepcopy(notebook['work'][parent['work_id']])
                        independent_id = independent['work_id']
                        break
                    await asyncio.sleep(.025)
                assert old is not None and not summaries
            finally:
                release_helper.set()
            assert await asyncio.to_thread(parked.wait, 30), (calls, owner_calls)
            deadline = monotonic() + 60
            while monotonic() < deadline:
                job, = worker.jobs(root, project)
                if fault == 'unknown' and job.state == 'needs_reconciliation' or fault == 'paid_before_intake' and job.state in ('completed', 'blocked'):
                    break
                await asyncio.sleep(.025)
            with closing(sqlite3.connect(worker.review.context(root, project)[3])) as db:
                state = dispatch.status(db, version)
                notebook = dispatch.ws.view(db, state['notebook'])
                rows = dispatch._history(db, version)
                record, = local_review.records(db, version)
                initial, = [entry for entry in record['results'] if entry['packet']['phase'] == 'initial']
                family = rejection.replay(db, version, 'peer_update_review', initial['packet']['binding'])
                requests = [row for row in rows if row['event']['op'] == 'peer_revision_requested']
                accepted = [row for row in rows if row['event']['op'] == 'peer_revision_accepted']
                workspace = specialist_rounds.history(db, dispatch.ws._subject(state['notebook']))
                ws_requests = [row for row in workspace if row['event']['op'] == 'peer_revision_requested']
            parent = state['tasks'][identities['parent']]
            assert notebook['work'][identities['old_work']] == old and seal(notebook['work'][identities['old_work']]) == seal(old)
            assert notebook['work'][independent_id] and state['tasks'][identities['helper']]['state'] == 'returned'
            assert initial['raw'] == bad_owner and initial['producer']['slot'] == 'review_peer_update'
            assert calls.count('lead') == calls.count('observer') == calls.count('repair_observer') == calls.count('custodian') == 1
            assert calls.count('repair_peer_update_review') == owner_calls.count('initial') == 1
            if fault == 'paid_before_intake':
                assert interrupted.is_set() and job.state == 'completed', (job.state, job.reason, calls)
                assert family['status'] == 'accepted' and family['result']['raw'] == fixed_owner
                assert (family['claim_ticket'], True) in readbacks
                assert initial['repair_binding'] == identities['repair_binding'] and initial['effective_raw'] == fixed_owner
                assert initial['effective_producer']['ticket'] == family['claim_ticket']
                assert len(requests) == len(ws_requests) == len(accepted) == 1
                assert requests[0]['event']['repair_binding'] == identities['repair_binding']
                assert requests[0]['event']['producer']['ticket'] == family['claim_ticket']
                assert calls.count('data') == 3 and owner_calls == ['initial', 'targeted'] and len(summaries) == 1
                assert parent['work_id'] != identities['old_work'] and record['status'] == 'accepted'
            else:
                assert job.state == 'needs_reconciliation' and family['status'] == 'claimed'
                assert initial['repair_binding'] is None and record['status'] == 'rejected'
                assert not requests and not ws_requests and not accepted and not summaries
                assert calls.count('data') == 2 and owner_calls == ['initial'] and parent['work_id'] == identities['old_work']
            before_calls = (list(calls), list(owner_calls))
            for _ in range(2):
                assert (await request('GET')).status_code == 200
                assert (await request('POST', '/jobs', json=submit)).json()['job_id'] == job.job_id
            await asyncio.sleep(.8)
            assert (calls, owner_calls) == before_calls
            with env.ws.connection() as db:
                receipts = [dict(ticket=key, result=json.loads(result), purpose=json.loads(grant)['purpose']) for key, result, grant in db.execute(
                    'SELECT r.request_key,r.result,g.document FROM model_receipts r JOIN model_grants g USING(grant_id) ORDER BY r.rowid')]
            assert len(receipts) == len({item['ticket'] for item in receipts}) == len(calls)
            assert sum(item['result']['status'] == 'unknown' for item in receipts) == int(fault == 'unknown')
            assert not project_closure.status(root, project)['closed']
            assert worker.chain_budget.project_status(root, project)['chain']['usage']['compute_attempts'] == 0
            print('PEER_OWNER_REPAIR_RECOVERY_EVIDENCE ' + json.dumps(dict(fault=fault, job=job.state, receipts=len(receipts),
                owner_phases=owner_calls, repair_binding=identities['repair_binding'], repair_ticket=family['claim_ticket'],
                requests=len(requests), workspace_requests=len(ws_requests), accepted_acks=len(accepted), old_work=identities['old_work'],
                current_work=parent['work_id'], independent_work=independent_id,
                tickets=[dict(ticket=item['ticket'][:12], slot=item['purpose'], status=item['result']['status'], usage=item['result'].get('usage')) for item in receipts]), ensure_ascii=False))
    asyncio.run(run())
