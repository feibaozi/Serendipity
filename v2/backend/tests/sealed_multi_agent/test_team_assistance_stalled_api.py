"""A helper's real no-progress terminal must reach the lead, preserving its parent."""
import asyncio
from collections import Counter
from contextlib import closing
from copy import deepcopy
import getpass
import json
import sqlite3
from time import monotonic

import httpx

from app.api import research_lab as api, research_role_transport as transport, research_team_worker as worker
from app.main import create_app
from app.research_lab import project_closure, team_consultation as consultation
from app.research_lab import team_dispatch as dispatch, team_rejection as rejection
from app.research_lab import team_stalled_review as stalled
from app.research_lab.chain_budget import ResearchChain, TEAM_OBSERVATION_LIMITS
from test_research_lab_dialogue_u2 import env, ROUTE
from test_team_dispatch import sample_reply
from test_team_dispatch_summary import answer


def test_assistance_no_progress_reaches_lead_without_replaying_seen_failure(env, monkeypatch):
    root = env.ws.root
    project = env.f.create('银行与科技盘中联动：核目录口径、覆盖限制及必要协助，保留独立成果。', env.d['dataset_id'])
    ResearchChain(env.ws).create(project, TEAM_OBSERVATION_LIMITS, confirmed_by=getpass.getuser(),
        ttl_seconds=600, mode='live', team_authorization='8' * 64)
    monkeypatch.setattr(transport.model_channel, 'configured_route', lambda: ROUTE)
    monkeypatch.setattr(worker, 'configured_route', lambda: ROUTE)
    calls, parent_inputs, owner_inputs, summaries, identities, owner_decisions = [], [], [], [], {}, []
    original_bad = dict(status='supported', finding='LOCAL_REJECTED_HELPER_OPINION', refs=['LOCAL_UNAPPROVED_HELPER_REF'])
    repaired_bad = dict(status='supported', finding='只改说明仍未核对引用合同。', refs=['ANOTHER_UNAPPROVED_HELPER_REF'])

    def assignment(body):
        return json.loads(json.loads(body['minimum_delivery'])['assignment'])

    def send(route, messages, output, *, before_send, build_messages):
        before_send()
        slot = build_messages.__self__.purpose.split(':')[1]
        body = json.loads(messages[1]['content'])
        calls.append(slot)
        if slot == 'lead':
            raw = dict(initial_answer='先核目录边界，具体覆盖问题可向同事求助，独立留存。',
                minimum_delivery='目录口径、覆盖依据与未决限制。', assignments=[
                    dict(task_ref='scope', role='data', goal='核资料口径及覆盖依据。',
                         completion_criteria='保留依据、限制和未决项。', refs=['dataset'], depends_on=[]),
                    dict(task_ref='archive', role='custodian', goal='独立核对材料留存。',
                         completion_criteria='保留当前材料与未核事项。', refs=['dataset'], depends_on=[])])
        elif slot == 'data':
            current = assignment(body)
            parent_inputs.append(deepcopy(body))
            identities['parent'] = current['task_id']
            if len(parent_inputs) == 1:
                raw = dict(ask_role=dict(role='observer', question='目录声明能否证明本题的实际覆盖？',
                    decision_use='决定哪些覆盖限制必须保留及下一步能做什么。', refs=['dataset'], continuation=None))
            elif len(parent_inputs) == 2:
                messages_seen, = current['peer_messages'].values()
                failure, = messages_seen
                assert failure['op'] == 'peer_failure' and failure['ref'] is None
                identities['seen_failure'] = failure['message_id']
                assert 'LOCAL_REJECTED_HELPER_OPINION' not in json.dumps(body)
                assert 'LOCAL_UNAPPROVED_HELPER_REF' not in json.dumps(body)
                raw = dict(task_progress=dict(summary='已接回同事明确失败，保留原资料范围与独立成果。',
                    evidence_refs=['dataset'], unresolved='仍需这条原协助请求的有效答复或负责人的有据处置。',
                    next_action='wait', approach='不重发原失败请求，等待同一协助上下文的可核新消息。',
                    decision_use='若协助停止就保留缺口并交件；若有有效回信则核其依据后继续。',
                    wait_for=dict(kind='peer', request_id=identities['request'])))
            else:
                # This path is future acceptance, not a fabricated message or direct application.
                messages_seen = current['peer_messages'][identities['request']]
                assert messages_seen[0]['message_id'] == identities['seen_failure']
                assert messages_seen[-1]['message_id'] != identities['seen_failure']
                assert messages_seen[-1]['op'] == 'peer_disposition'
                assert messages_seen[-1]['reply'] is None and messages_seen[-1]['ref'] is None
                assert messages_seen[-1]['decision']['action'] == 'stop_affected'
                assert messages_seen[-1]['decision']['affected_task_ids'] == [identities['helper']]
                assert 'source_scope' not in messages_seen[-1]
                identities['disposition'] = messages_seen[-1]['message_id']
                raw = sample_reply('data', 'dataset')
                raw['limits'][0]['text'] = '负责人已处置协助停滞，仍无实际覆盖观测，本任务保留缺口。'
        elif slot == 'custodian':
            raw = sample_reply('custodian', 'dataset')
        elif slot == 'observer':
            current = assignment(body)
            identities.update(helper=current['task_id'], request=current['request_id'])
            raw = deepcopy(original_bad)
        elif slot == 'repair_observer':
            assert body['stage'] == 'assistance'
            assert body['evidence']['request_id'] == identities['request']
            assert body['evidence']['parent_task_id'] == identities['parent']
            assert body['evidence']['task_id'] == identities['helper']
            assert 'LOCAL_REJECTED_HELPER_OPINION' not in json.dumps(messages)
            assert 'LOCAL_UNAPPROVED_HELPER_REF' not in json.dumps(messages)
            raw = deepcopy(repaired_bad)
        elif slot == 'review_stalled':
            owner_inputs.append(deepcopy(body))
            assert body['source']['stage'] == 'assistance', 'A helper terminal must never be relabelled as primary'
            helper, = [item for item in body['tasks'] if item['task_id'] == identities['helper']]
            assert helper['kind'] == 'assistance' and helper['state'] == 'failed'
            raw = dict(action='stop_affected', reason='原协助答复与本人补正未纠正来源合同，停止该helper，保留父任务与已有独立成果。',
                       affected_task_ids=[identities['helper']])
            owner_decisions.append(deepcopy(raw))
        else:
            assert slot == 'summary'
            summaries.append(deepcopy(body['evidence']))
            raw = answer(body['evidence'], 'wait_material')
        return dict(content=json.dumps(raw), finish_reason='stop', usage=dict(prompt_tokens=10, completion_tokens=20))

    monkeypatch.setattr(transport.model_channel, 'send_once', send)
    app = create_app()
    app.dependency_overrides[api.require_local_operator] = lambda: None
    url = f'/api/v2/research-lab/projects/{project}/team-review'

    async def request(method, suffix='', **kwargs):
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url='http://127.0.0.1') as client:
            return await client.request(method, url + suffix, **kwargs)

    async def run():
        async with app.router.lifespan_context(app):
            version = (await request('GET')).json()['review_version']
            submit = dict(review_version=version, allow_role_projection=True)
            assert (await request('POST', '/jobs', json=submit)).status_code == 202
            deadline = monotonic() + 20
            while monotonic() < deadline:
                job, = worker.jobs(root, project)
                if job.state in ('completed', 'blocked', 'needs_reconciliation'):
                    break
                await asyncio.sleep(.025)
            with closing(sqlite3.connect(worker.review.context(root, project)[3])) as db:
                state = dispatch.status(db, version)
                parent, helper = state['tasks'][identities['parent']], state['tasks'][identities['helper']]
                independent, = [item for item in state['tasks'].values() if item['role'] == 'custodian']
                history = dispatch._history(db, version)
                helper_sent = next(row['event'] for row in history if row['event']['op'] == 'dispatch'
                    and row['event']['task_id'] == helper['task_id'])
                family_key = transport.task_ticket(project, version, helper_sent['request'])
                family = rejection.replay(db, version, 'assistance', family_key)
                source = dict(stage='assistance', request_binding=family_key,
                    terminal_result_binding=family['result']['binding'], terminal_status='no_progress')
                record = stalled.replay(db, version, source)
                peer = consultation.view(db, version, identities['request'])
                notebook = dispatch.ws.view(db, state['notebook'])
            with env.ws.connection() as db:
                receipts = [(key, json.loads(result), json.loads(grant)['purpose']) for key, result, grant in db.execute(
                    'SELECT r.request_key,r.result,g.document FROM model_receipts r JOIN model_grants g USING(grant_id) ORDER BY r.rowid')]
            assert family['status'] == 'no_progress' and len(family['claims']) == 1
            assert family['result']['raw'] == repaired_bad and family['rejections'][0]['raw'] == original_bad
            assert owner_inputs, dict(job=job.state, reason=job.reason, calls=Counter(calls), source_stage='assistance',
                family_key=family_key, terminal_result_binding=family['result']['binding'], parent=parent['state'],
                helper=helper['state'], independent_work=independent['work_id'])
            assert helper['state'] == 'stopped' and helper['kind'] == 'assistance' and helper['work_id'] is None
            assert independent['state'] == 'returned' and independent['work_id'] in notebook['work']
            assert parent['state'] == 'returned' and parent['work_id'] in notebook['work'] and len(parent_inputs) == 3
            assert parent['progress']['wait_for'] == dict(kind='peer', request_id=identities['request'])
            assert parent['wait_basis'] == dict(request_id=identities['request'], reply_binding=identities['seen_failure'])
            failure, disposition = peer['messages']
            assert failure['op'] == 'failure' and failure['message_id'] == identities['seen_failure']
            assert disposition['op'] == 'disposition' and disposition['message_id'] == identities['disposition']
            assert disposition['failure_message_id'] == failure['message_id'] and disposition['decision'] == owner_decisions[0]
            assert peer['answer'] is None and parent['peer_replies'][identities['request']]['message_id'] == disposition['message_id']
            assert family['claim']['evidence']['repair_of_failure'] == failure['message_id']
            assert Counter(calls) == Counter(lead=1, data=3, custodian=1, observer=1, repair_observer=1, review_stalled=1, summary=1)
            assert len(receipts) == len({key for key, _, _ in receipts}) == 9
            assert all(result['status'] == 'returned' for _, result, _ in receipts)
            original_receipt, = [result for key, result, _ in receipts if key == family_key]
            repair_receipt, = [result for key, result, _ in receipts if key == family['claim_ticket']]
            assert original_receipt['understanding'] == original_bad and repair_receipt['understanding'] == repaired_bad
            assert not project_closure.status(root, project)['closed']
            assert worker.chain_budget.project_status(root, project)['chain']['usage']['compute_attempts'] == 0
            assert len(owner_inputs) == 1 and owner_inputs[0]['source'] == source
            assert owner_inputs[0]['peer_context']['failure_message_id'] == failure['message_id']
            assert record['status'] == 'accepted' and record['decision'] == owner_decisions[0]
            assert record['application'] == dict(kind='assistance_stop', binding=disposition['stop_binding'])
            assert job.state == 'completed' and len(summaries) == 1
            assert summaries[0]['peer_assistance'][0]['state'] == 'stopped'
            submitted = next(item for item in summaries[0]['items'] if item['task_id'] == parent['task_id'])
            assert submitted['work_id'] == parent['work_id']
            assert submitted['peer_messages_at_submission'][identities['request']][-1]['message_id'] == disposition['message_id']
            before = list(calls)
            for _ in range(2):
                public = await request('GET')
                assert public.status_code == 200
                shown = {item['task_id']: item for item in public.json()['tasks']}
                last_message = shown[parent['task_id']]['peer_messages'][-1]
                assert last_message['kind'] == 'peer_disposition'
                assert last_message['text'] == owner_decisions[0]['reason']
                public_review, = public.json()['stalled_reviews']
                assert public_review['source'] == source and public_review['affected_task_ids'] == [helper['task_id']]
                assert (await request('POST', '/jobs', json=submit)).json()['job_id'] == job.job_id
            await asyncio.sleep(.6)
            assert calls == before

    asyncio.run(run())
