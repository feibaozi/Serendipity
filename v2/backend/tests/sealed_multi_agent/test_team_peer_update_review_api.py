"""A paid peer correction arriving after submission needs an explicit local review."""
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
from app.research_lab import project_closure, team_consultation as peer
from app.research_lab import team_dispatch as dispatch, team_rejection as rejection
from app.research_lab.planning import seal
from app.research_lab.chain_budget import ResearchChain, TEAM_OBSERVATION_LIMITS
from test_research_lab_dialogue_u2 import env, ROUTE
from test_team_dispatch import sample_reply
from test_team_dispatch_summary import answer


@pytest.mark.parametrize('owner_action', ['request_revision', 'maintain', 'hold', 'rejected'])
def test_late_peer_correction_cannot_silently_adopt_parent_work_that_only_saw_failure(env, monkeypatch, owner_action):
    root = env.ws.root
    project = env.f.create('银行与科技盘中联动：核目录口径与覆盖依据，已得成果逐项保留。', env.d['dataset_id'])
    ResearchChain(env.ws).create(project, TEAM_OBSERVATION_LIMITS, confirmed_by=getpass.getuser(),
        ttl_seconds=600, mode='live', team_authorization='8' * 64)
    monkeypatch.setattr(transport.model_channel, 'configured_route', lambda: ROUTE)
    monkeypatch.setattr(worker, 'configured_route', lambda: ROUTE)
    release_repair, repair_waiting = Event(), Event()
    calls, parent_inputs, summaries, summary_replies, unexpected_requests, identities = [], [], [], [], [], {}
    local_reviews, owner_repairs = [], []
    original_bad = dict(status='supported', finding='LOCAL_REJECTED_HELPER_OPINION', refs=['LOCAL_UNAPPROVED_REF'])
    late_reply = dict(status='supported', finding='目录只支持口径说明，实际覆盖仍需另有可核依据。', refs=['dataset'])

    def assignment(body):
        return json.loads(json.loads(body['minimum_delivery'])['assignment'])

    def send(route, messages, output, *, before_send, build_messages):
        before_send()
        slot = build_messages.__self__.purpose.split(':')[1]
        body = json.loads(messages[1]['content'])
        calls.append(slot)
        if slot == 'lead':
            raw = dict(initial_answer='资料与独立留存并行，具体覆盖问题由数据角色向同事核查。',
                minimum_delivery='有据口径、覆盖限制与独立留存意见。', assignments=[
                    dict(task_ref='scope', role='data', goal='核目录口径及覆盖依据。',
                         completion_criteria='交出处和当前缺口。', refs=['dataset'], depends_on=[]),
                    dict(task_ref='archive', role='custodian', goal='独立核对材料留存。',
                         completion_criteria='保留当前材料和未核项。', refs=['dataset'], depends_on=[])])
        elif slot == 'custodian':
            raw = sample_reply('custodian', 'dataset')
        elif slot == 'data':
            current = assignment(body)
            identities['parent'] = current['task_id']
            parent_inputs.append(deepcopy(body))
            if len(parent_inputs) == 1:
                raw = dict(ask_role=dict(role='observer', question='目录能否证明实际覆盖？',
                    decision_use='决定当前交付中哪些覆盖限制必须保留。', refs=['dataset'], continuation=None))
            elif len(parent_inputs) == 2:
                seen = current['peer_messages'][identities['request']]
                assert len(seen) == 1 and seen[0]['op'] == 'peer_failure'
                identities['seen_failure'] = seen[0]['message_id']
                assert late_reply['finding'] not in json.dumps(body, ensure_ascii=False)
                raw = sample_reply('data', 'dataset')
                raw['limits'][0]['text'] = '尚未取得同事的有效回信；当前仅保留已审资料可支持的口径与覆盖缺口。'
            else:
                assert current['peer_revision'] and current['task_id'] == identities['parent']
                seen = current['peer_messages'][identities['request']]
                assert seen[-1]['reply'] == late_reply and seen[0]['message_id'] == identities['seen_failure']
                raw = sample_reply('data', 'dataset')
                raw['limits'][0].update(text='新回信只支持目录口径，实际覆盖仍需另有依据。', refs=['peer:' + identities['request']])
        elif slot == 'observer':
            current = assignment(body)
            identities.update(helper=current['task_id'], request=current['request_id'])
            raw = deepcopy(original_bad)
        elif slot == 'repair_observer':
            assert body['stage'] == 'assistance' and body['evidence']['request_id'] == identities['request']
            assert 'LOCAL_REJECTED_HELPER_OPINION' not in json.dumps(messages)
            assert 'LOCAL_UNAPPROVED_REF' not in json.dumps(messages)
            repair_waiting.set()
            assert release_repair.wait(25), 'The ordinary late peer reply was not released after parent submission'
            raw = deepcopy(late_reply)
        elif slot == 'review_peer_update':
            local_reviews.append(deepcopy(body))
            assert body['source']['task_id'] == identities['parent']
            assert body['source']['old_work_id'] == identities['old_work']
            if body['phase'] == 'initial':
                if owner_action == 'request_revision':
                    raw = dict(action='request_revision', reason='新合法回信晚于原交件，需要原作者核其对覆盖限制的影响。',
                        focus='区分新回信支持的口径与仍未核实的实际覆盖。', decision_use='据复核决定哪些旧限制维持、哪些表述需更新。',
                        refs=[ref for ref in body['materials'] if ref != '_question'])
                elif owner_action == 'maintain':
                    raw = dict(action='maintain', reason='新回信仍只支持目录口径；原成果保留覆盖未知的限制，可维持。')
                elif owner_action == 'hold':
                    raw = dict(action='hold', reason='新回信尚不能澄清实际覆盖。', reopen_when='取得可核覆盖资料后再复核。')
                else:
                    raw = dict(action='request_revision', reason='LOCAL_REJECTED_OWNER_OPINION',
                        focus='核对新回信。', decision_use='决定下一步。', refs=['LOCAL_UNAPPROVED_OWNER_REF'])
            else:
                assert body['phase'] == 'targeted' and body['new_work_id'] != identities['old_work']
                raw = dict(action='accept_revision', reason='新阶段意见已使用实际回信，并明确保留实际覆盖未知。')
        elif slot == 'repair_peer_update_review':
            owner_repairs.append(deepcopy(body))
            base = body['evidence']
            assert body['stage'] == 'peer_update_review' and base['phase'] == 'initial'
            assert base['source']['old_work_id'] == identities['old_work']
            assert 'LOCAL_REJECTED_OWNER_OPINION' not in json.dumps(messages)
            assert 'LOCAL_UNAPPROVED_OWNER_REF' not in json.dumps(messages)
            raw = dict(action='request_revision', reason='按确切新回信和完整获准范围核查原成果。',
                focus='区分目录支持的口径与实际覆盖未知。', decision_use='判断原成果哪些限制需更新。',
                refs=[ref for ref in base['materials'] if ref != '_question'])
        elif slot == 'summary':
            summaries.append(deepcopy(body['evidence']))
            raw = answer(body['evidence'], 'wait_material')
            summary_replies.append(deepcopy(raw))
        else:
            unexpected_requests.append(dict(slot=slot, body=body))
            raise AssertionError('A new local-review reply contract must be frozen before this fixture can author it')
        return dict(content=json.dumps(raw), finish_reason='stop', usage=dict(prompt_tokens=10, completion_tokens=20))

    monkeypatch.setattr(transport.model_channel, 'send_once', send)
    app = create_app()
    app.dependency_overrides[api.require_local_operator] = lambda: None
    url = f'/api/v2/research-lab/projects/{project}/team-review'

    async def request(method, suffix='', **kwargs):
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url='http://127.0.0.1') as client:
            return await client.request(method, url + suffix, **kwargs)

    def snapshot(version):
        with closing(sqlite3.connect(worker.review.context(root, project)[3])) as db:
            state = dispatch.status(db, version)
            notebook = dispatch.ws.view(db, state['notebook'])
            return state, notebook

    async def run():
        async with app.router.lifespan_context(app):
            version = (await request('GET')).json()['review_version']
            assert (await request('POST', '/jobs', json=dict(review_version=version, allow_role_projection=True))).status_code == 202
            try:
                assert await asyncio.to_thread(repair_waiting.wait, 12), calls
                deadline = monotonic() + 12
                before = None
                while monotonic() < deadline:
                    state, notebook = snapshot(version)
                    parent = state['tasks'].get(identities.get('parent'))
                    independent = next((task for task in state['tasks'].values() if task['role'] == 'custodian'), None)
                    if parent and independent and parent['state'] == independent['state'] == 'returned':
                        before = deepcopy(notebook['work'][parent['work_id']])
                        independent_work = independent['work_id']
                        break
                    await asyncio.sleep(.025)
                assert before is not None, dict(calls=Counter(calls), parent=parent, independent=independent)
                assert len(parent_inputs) == 2 and not summaries and not release_repair.is_set()
                old_work_id, old_work_hash = parent['work_id'], seal(before)
                identities['old_work'] = old_work_id
                old_seen = json.loads(before['packet']['assignment'])['peer_messages'][identities['request']]
                assert len(old_seen) == 1 and old_seen[0]['message_id'] == identities['seen_failure']
                assert 'peer_review_pending' not in parent or not parent['peer_review_pending']
            finally:
                # Normal ordering control only: no timeout, unknown, crash, or paid receipt is injected.
                release_repair.set()
            # This chain now includes two separately proven lead reviews and a
            # new author submission, beyond the former direct-summary path.
            deadline = monotonic() + 45
            while monotonic() < deadline:
                job, = worker.jobs(root, project)
                if job.state in ('completed', 'blocked', 'needs_reconciliation'):
                    break
                if owner_action in ('hold', 'rejected') and job.state == 'waiting' and local_reviews:
                    break
                await asyncio.sleep(.025)
            with closing(sqlite3.connect(worker.review.context(root, project)[3])) as db:
                state = dispatch.status(db, version)
                rows = dispatch._history(db, version)
                parent, helper = state['tasks'][identities['parent']], state['tasks'][identities['helper']]
                conversation = peer.view(db, version, identities['request'])
                helper_sent = next(row['event'] for row in rows if row['event']['op'] == 'dispatch' and row['event']['task_id'] == helper['task_id'])
                family_key = transport.task_ticket(project, version, helper_sent['request'])
                family = rejection.replay(db, version, 'assistance', family_key)
                notebook = dispatch.ws.view(db, state['notebook'])
            with env.ws.connection() as db:
                receipts = [dict(ticket=key, result=json.loads(result), slot=json.loads(grant)['purpose']) for key, result, grant in db.execute(
                    'SELECT r.request_key,r.result,g.document FROM model_receipts r JOIN model_grants g USING(grant_id) ORDER BY r.rowid')]
            assert family['status'] == 'accepted' and helper['state'] == 'returned' and helper['work_id'] in notebook['work']
            failure, late = conversation['messages']
            assert failure['op'] == 'failure' and failure['message_id'] == identities['seen_failure']
            assert late['op'] == 'repair_answer' and late['repair_of_failure'] == failure['message_id']
            assert late['message_id'] != failure['message_id'] and late['reply'] == late_reply
            assert late['work_id'] == helper['work_id'] and late['task_id'] == helper['task_id']
            assert notebook['work'][old_work_id] == before
            assert seal(notebook['work'][old_work_id]) == old_work_hash
            assert notebook['work'][independent_work]
            assert json.loads(notebook['work'][old_work_id]['packet']['assignment'])['peer_messages'][identities['request']] == old_seen
            assert calls.count('observer') == calls.count('repair_observer') == calls.count('custodian') == 1
            assert not any(row['event']['op'] == 'feedback' for row in rows)
            assert not unexpected_requests
            assert len(receipts) == len({item['ticket'] for item in receipts})
            original, = [item for item in receipts if item['ticket'] == family_key]
            repaired, = [item for item in receipts if item['ticket'] == family['claim_ticket']]
            assert original['result']['status'] == repaired['result']['status'] == 'returned'
            assert original['result']['understanding'] == original_bad and repaired['result']['understanding'] == late_reply
            public = (await request('GET')).json()
            assert public['can_start'] is False and public['can_prepare_plan'] is False
            assert not project_closure.status(root, project)['closed']
            assert worker.chain_budget.project_status(root, project)['chain']['usage']['compute_attempts'] == 0
            premature = []
            for packet, raw in zip(summaries, summary_replies, strict=True):
                submitted = next(item for item in packet['items'] if item['task_id'] == parent['task_id'])
                selected = next(item for item in raw['items'] if item['task_id'] == parent['task_id'])
                if (submitted['peer_review_pending'].get(identities['request']) == late['message_id']
                        and selected['outcome'] == 'adopt' and selected['work_id'] == old_work_id):
                    premature.append(dict(old_work_id=old_work_id, unread_message_id=late['message_id']))
            assert not premature, dict(job=job.state, reason=job.reason, calls=dict(Counter(calls)),
                parent_work=old_work_id, parent_work_hash=old_work_hash, old_failure=failure['message_id'],
                paid_new_message=late['message_id'], repair_ticket=family['claim_ticket'], independent_work=independent_work,
                summary_count=len(summaries), summary_next_steps=[item['next_step'] for item in summary_replies],
                premature_adoptions=premature)
            if owner_action == 'rejected':
                assert calls.count('repair_peer_update_review') == 1, dict(job=job.state, reason=job.reason,
                    calls=dict(Counter(calls)), reviews=public['peer_update_reviews'],
                    old_work_id=old_work_id, independent_work=independent_work)
                assert job.state == 'completed'
                assert len(owner_repairs) == 1 and [item['phase'] for item in local_reviews] == ['initial', 'targeted']
                assert parent['work_id'] != old_work_id and len(parent_inputs) == 3 and not parent.get('peer_review_pending')
                assert len(summaries) == 1
                assert next(item for item in summaries[0]['items'] if item['task_id'] == parent['task_id'])['work_id'] == parent['work_id']
                with closing(sqlite3.connect(worker.review.context(root, project)[3])) as db:
                    owner_family = rejection.replay(db, version, 'peer_update_review', local_reviews[0]['binding'])
                assert owner_family['status'] == 'accepted'
                assert owner_family['rejections'][0]['raw']['reason'] == 'LOCAL_REJECTED_OWNER_OPINION'
                assert owner_family['result']['producer']['slot'] == 'repair_peer_update_review'
                before_calls = list(calls)
                for _ in range(2):
                    assert (await request('GET')).status_code == 200
                    assert (await request('POST', '/jobs', json=dict(review_version=version,allow_role_projection=True))).json()['job_id'] == job.job_id
                await asyncio.sleep(.5)
                assert calls == before_calls
                return
            assert [item['phase'] for item in local_reviews] == (['initial', 'targeted'] if owner_action == 'request_revision' else ['initial'])
            assert len(parent_inputs) == (3 if owner_action == 'request_revision' else 2)
            if owner_action == 'hold':
                assert parent['work_id'] == old_work_id and parent['peer_review_pending']
                assert job.state == 'waiting' and not summaries
                assert public['peer_update_reviews'][0]['status'] == 'hold'
                assert public['peer_update_reviews'][0]['application'] is None
            else:
                assert not parent.get('peer_review_pending') and job.state == 'completed'
                assert len(summaries) == 1 and calls.count('summary') == 1
                assert next(item for item in summaries[0]['items'] if item['task_id'] == parent['task_id'])['work_id'] == parent['work_id']
                if owner_action == 'request_revision':
                    assert parent['work_id'] != old_work_id
                    assert json.loads(notebook['work'][parent['work_id']]['packet']['assignment'])['peer_messages'][identities['request']][-1]['message_id'] == late['message_id']
                else:
                    assert parent['work_id'] == old_work_id
                    assert public['peer_update_reviews'][0]['decision']['action'] == 'maintain'
            before_calls = list(calls)
            for _ in range(2):
                assert (await request('GET')).status_code == 200
                assert (await request('POST', '/jobs', json=dict(review_version=version,allow_role_projection=True))).json()['job_id'] == job.job_id
            await asyncio.sleep(.5)
            assert calls == before_calls

    asyncio.run(run())
