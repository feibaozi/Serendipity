"""A real helper action no-progress family reaches its lead and the original parent request."""
import asyncio
from collections import Counter
from contextlib import closing
from copy import deepcopy
import getpass
import json
import sqlite3
from time import monotonic
from threading import Event

import httpx

from app.api import research_lab as api, research_role_transport as transport, research_team_worker as worker
from app.main import create_app
from app.research_lab import project_closure, team_consultation as consultation, team_dispatch as dispatch
from app.research_lab import team_rejection as rejection, team_stalled_review as stalled
from app.research_lab.chain_budget import ResearchChain, TEAM_OBSERVATION_LIMITS
from test_research_lab_dialogue_u2 import env, ROUTE
from test_team_dispatch import sample_reply
from test_team_dispatch_summary import answer


def test_helper_task_action_no_progress_reassignment_reaches_parent_and_summary(env, monkeypatch):
    root = env.ws.root
    project = env.f.create('银行与科技盘中联动：核目录口径、覆盖限制及必要协助，保留独立成果。', env.d['dataset_id'])
    ResearchChain(env.ws).create(project, TEAM_OBSERVATION_LIMITS, confirmed_by=getpass.getuser(),
        ttl_seconds=600, mode='live', team_authorization='8' * 64)
    monkeypatch.setattr(transport.model_channel, 'configured_route', lambda: ROUTE)
    monkeypatch.setattr(worker, 'configured_route', lambda: ROUTE)
    calls, parent_inputs, owner_inputs, replacement_inputs, summaries, identities = [], [], [], [], [], {}
    parent_waited = Event()
    def invalid_progress(text, next_action):
        return dict(task_progress=dict(summary=text, evidence_refs=['dataset'],
            unresolved='目录能否证明实际覆盖仍未知。', next_action=next_action,
            approach='核对目录声明与覆盖证据的区别。', decision_use='决定父任务应保留的覆盖缺口。', wait_for=None))

    original_bad = invalid_progress('LOCAL_REJECTED_HELPER_ACTION_TEXT', 'advance')
    repaired_bad = invalid_progress('只换说明，原进度枚举仍不合法。', 'still-invalid-action')
    original_ask = dict(role='observer', question='目录声明能否证明本题的实际覆盖？',
        decision_use='决定哪些覆盖限制必须保留及下一步能做什么。', refs=['dataset'], continuation=None)
    owner_decision = None

    def assignment(body):
        return json.loads(json.loads(body['minimum_delivery'])['assignment'])

    def waiting():
        return dict(task_progress=dict(summary='原协助仍需有效回信，保留原问题及已有独立成果。', evidence_refs=['dataset'],
            unresolved='当前仍无同一协助上下文的有效答复。', next_action='wait',
            approach='等待原请求可核的新承办答复，不重发原失败票。',
            decision_use='收到真实答复后核其依据，再决定保留哪些缺口及如何交件。',
            wait_for=dict(kind='peer', request_id=identities['request'])))

    def send(route, messages, output, *, before_send, build_messages):
        nonlocal owner_decision
        before_send()
        slot = build_messages.__self__.purpose.split(':')[1]
        body = json.loads(messages[1]['content'])
        calls.append(slot)
        if slot == 'lead':
            raw = dict(initial_answer='先核目录边界，必要时向同事求助；留存工作独立推进。',
                minimum_delivery='有据的目录口径、覆盖限制及未决项。', assignments=[
                    dict(task_ref='scope', role='data', goal='核资料口径及覆盖依据。',
                         completion_criteria='保留依据、限制和未决项。', refs=['dataset'], depends_on=[]),
                    dict(task_ref='archive', role='custodian', goal='独立核对材料留存。',
                         completion_criteria='保留当前材料与未核事项。', refs=['dataset'], depends_on=[])])
        elif slot == 'custodian':
            raw = sample_reply('custodian', 'dataset')
        elif slot == 'data':
            current = assignment(body)
            parent_inputs.append(deepcopy(body))
            identities['parent'] = current['task_id']
            if len(parent_inputs) == 1:
                raw = dict(ask_role=deepcopy(original_ask))
            else:
                seen = current['peer_messages'][identities['request']]
                assert seen[0]['op'] == 'peer_failure'
                identities['seen_failure'] = seen[0]['message_id']
                actual_answers = [message for message in seen if message.get('reply') is not None
                                  and message['reply'].get('finding') == '新承办仅确认目录口径；实际覆盖仍需独立证据。']
                if actual_answers:
                    raw = sample_reply('data', 'dataset')
                    raw['limits'][0]['text'] = '已核同事真实回信，仍不能把目录声明当成实际覆盖观测。'
                    raw['limits'][0]['refs'] = ['peer:' + identities['request']]
                else:
                    raw = waiting()
                    parent_waited.set()
        elif slot == 'observer':
            current = assignment(body)
            identities.update(helper=current['task_id'], request=current['request_id'])
            assert current['kind'] == 'assistance'
            raw = deepcopy(original_bad)
        elif slot == 'repair_observer':
            assert body['stage'] == 'task_action' and body['evidence']['kind'] == 'assistance'
            assert body['evidence']['action_kind'] == 'task_progress' and body['evidence']['request_id'] == identities['request']
            assert 'repair_of_failure' not in body['evidence']
            assert any('next_action' in issue['path'] for issue in body['safe_errors']['issues'])
            assert 'LOCAL_REJECTED_HELPER_ACTION_TEXT' not in json.dumps(messages)
            assert str(root) not in json.dumps(messages)
            raw = deepcopy(repaired_bad)
        elif slot == 'review_stalled':
            assert parent_waited.wait(5), 'The existing parent task must independently receive its helper failure and choose peer wait'
            owner_inputs.append(deepcopy(body))
            assert body['source']['stage'] == 'task_action' and body['task_kind'] == 'assistance'
            assert body['action_kind'] == 'task_progress'
            assert body['peer_context']['helper_task_id'] == identities['helper']
            assert body['peer_context']['request_id'] == identities['request']
            owner_decision = dict(action='replace_task', reason='保留原协助问题，改请复核职责核对目录声明与实际覆盖的证据边界。',
                new_task=dict(role='challenge', goal=body['peer_context']['question'],
                    completion_criteria='对原求助问题给有出处的边界意见，缺实证时明确未知。', refs=['dataset'], depends_on=[],
                    approach='逐项区分目录声明和实际覆盖证据；引用当前材料能证明的部分。',
                    decision_use=body['peer_context']['decision_use']), redirects=[])
            raw = deepcopy(owner_decision)
        elif slot == 'repair_stalled_review':
            # The lead maintains its research choice; the test never substitutes stop_affected.
            assert owner_decision is not None and body['evidence']['source']['stage'] == 'task_action'
            raw = deepcopy(owner_decision)
        elif slot == 'challenge':
            current = assignment(body)
            assert current['kind'] == 'assistance', 'A replacement helper must not become a primary Challenge advice task'
            assert current['request_id'] == identities['request'] and current['parent_task_id'] == identities['parent']
            replacement_inputs.append(deepcopy(body))
            raw = dict(status='supported', finding='新承办仅确认目录口径；实际覆盖仍需独立证据。', refs=['dataset'])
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
            assert (await request('POST', '/jobs', json=dict(review_version=version, allow_role_projection=True))).status_code == 202
            deadline = monotonic() + 20
            while monotonic() < deadline:
                job, = worker.jobs(root, project)
                if job.state in ('completed', 'blocked', 'needs_reconciliation') or (
                        job.state == 'waiting' and calls.count('repair_stalled_review')):
                    break
                await asyncio.sleep(.025)
            with closing(sqlite3.connect(worker.review.context(root, project)[3])) as db:
                state = dispatch.status(db, version)
                parent, helper = state['tasks'][identities['parent']], state['tasks'][identities['helper']]
                independent, = [item for item in state['tasks'].values() if item['role'] == 'custodian']
                history = dispatch._history(db, version)
                original_helper = next(row['event'] for row in history if row['event']['op'] == 'dispatch'
                                       and row['event']['task_id'] == helper['task_id'])
                key = transport.task_ticket(project, version, original_helper['request'])
                family = rejection.replay(db, version, 'task_action', key)
                assert rejection.replay(db, version, 'assistance', key) is None
                source = dict(stage='task_action', request_binding=key, terminal_result_binding=family['result']['binding'],
                              terminal_status='no_progress')
                record = stalled.replay(db, version, source)
                correction = rejection.replay(db, version, 'stalled_review', record['claim']['binding']) if record else None
                conversation = consultation.view(db, version, identities['request'])
                new_helpers = [item for item in state['tasks'].values() if item['kind'] == 'assistance' and item['task_id'] != identities['helper']]
                notebook = dispatch.ws.view(db, state['notebook'])
            with env.ws.connection() as db:
                receipts = [dict(ticket=key, result=json.loads(result), slot=json.loads(grant)['purpose'])
                    for key, result, grant in db.execute('SELECT r.request_key,r.result,g.document FROM model_receipts r JOIN model_grants g USING(grant_id) ORDER BY r.rowid')]
            assert family['status'] == 'no_progress' and family['result']['raw'] == repaired_bad
            assert family['stage'] == 'task_action' and family['origin']['kind'] == 'assistance'
            assert family['origin']['action_kind'] == 'task_progress' and family['application'] is None
            assert 'repair_of_failure' not in family['origin']
            assert not any(row['event']['op'] == 'checkpoint' and row['event']['task_id'] == helper['task_id'] for row in history)
            assert family['rejections'][0]['raw'] == original_bad and len(family['claims']) == 1
            assert independent['state'] == 'returned' and independent['work_id'] in notebook['work']
            assert conversation['request'] == original_ask and conversation['messages'][0]['message_id'] == identities['seen_failure']
            assert calls.count('observer') == calls.count('repair_observer') == 1
            assert len(receipts) == len({item['ticket'] for item in receipts})
            assert all(item['result']['status'] == 'returned' for item in receipts)
            assert not project_closure.status(root, project)['closed']
            assert worker.chain_budget.project_status(root, project)['chain']['usage']['compute_attempts'] == 0
            evidence = dict(project=project, version=version, job=job.state, reason=job.reason, calls=dict(Counter(calls)),
                parent=parent['state'], helper=helper['state'], independent_work=independent['work_id'],
                owner_status=record['status'] if record else None, owner_repair_status=correction['status'] if correction else None,
                new_assistance_count=len(new_helpers), new_role_tickets=sum(item['slot'] == 'precompute_team:challenge' for item in receipts),
                receipts=[dict(ticket=item['ticket'][:12], slot=item['slot'], status=item['result']['status'], usage=item['result'].get('usage')) for item in receipts])
            print('HELPER_ACTION_STALLED_EVIDENCE ' + json.dumps(evidence, ensure_ascii=False))
            assert new_helpers, evidence
            assert len(new_helpers) == 1
            successor, = new_helpers
            assert replacement_inputs, 'The lead-selected assistance successor must receive a real paid role request'
            assert successor['role'] == 'challenge' and successor['kind'] == 'assistance'
            assert successor['request_id'] == identities['request'] and successor['parent_task_id'] == parent['task_id']
            assert successor['state'] == 'returned' and successor['work_id'] in notebook['work']
            assert successor['predecessor_task_id'] == helper['task_id'] and helper['replaced_by'] == successor['task_id']
            assert helper['state'] == 'stopped' and helper['work_id'] is None
            assert conversation['task_id'] == helper['task_id'] and conversation['active_task_id'] == successor['task_id']
            assignee = conversation['assignees'][successor['task_id']]
            assert assignee['origin_kind'] == 'owner_reassignment'
            assert assignee['application_binding'] == successor['creator_application']
            assert conversation['answer']['task_id'] == successor['task_id']
            assert conversation['answer']['work_id'] == successor['work_id']
            helper_work = notebook['work'][successor['work_id']]
            assert helper_work['raw']['schema'] == 'team_peer_work_v1'
            assert helper_work['raw']['receipt']['raw'] == conversation['answer']['reply']
            assert parent['state'] == 'returned' and parent['work_id'] in notebook['work']
            assert 'peer:' + identities['request'] in notebook['work'][parent['work_id']]['refs']
            assert record['status'] == 'accepted' and record['decision'] == owner_decision
            assert record['application'] == dict(kind='assistance_replaced', binding=successor['creator_application'])
            assert calls.count('review_stalled') == 1 and calls.count('challenge') == 1
            assert len(parent_inputs) >= 3
            assert len(receipts) == 7 + len(parent_inputs)
            assert conversation['messages'][0]['op'] == 'failure'
            assert not any(row['event']['op'] == 'action_repair_begin' and row['event']['task_id'] == helper['task_id'] for row in history)
            assert all(item['source']['stage'] == 'task_action' and item['task_kind'] == 'assistance' for item in summaries[0]['stalled_reviews'])
            assert 'repair_stalled_review' not in calls
            visible = json.dumps(replacement_inputs[0], ensure_ascii=False)
            assert owner_decision['new_task']['approach'] in visible and owner_decision['new_task']['decision_use'] in visible
            assert job.state == 'completed' and len(summaries) == 1
            reviewed = {item['task_id']: item for item in summaries[0]['peer_assistance']}
            assert reviewed[helper['task_id']]['state'] == 'stopped' and reviewed[helper['task_id']]['work_id'] is None
            assert reviewed[successor['task_id']]['work_id'] == successor['work_id']
            submitted = next(item for item in summaries[0]['items'] if item['task_id'] == parent['task_id'])
            seen_messages = submitted['peer_messages_at_submission'][identities['request']]
            assert any(item['op'] == 'peer_reassignment' for item in seen_messages)
            assert seen_messages[-1]['work_id'] == successor['work_id']
            before = list(calls)
            for _ in range(2):
                public = (await request('GET')).json()
                shown = {item['task_id']: item for item in public['tasks']}
                assert shown[helper['task_id']]['replaced_by'] == successor['task_id']
                assert shown[successor['task_id']]['predecessor_task_id'] == helper['task_id']
                public_review, = public['stalled_reviews']
                assert public_review['source'] == source and public_review['task_kind'] == 'assistance'
                assert public_review['successor_task_id'] == successor['task_id']
                assert public['summary']['next_step'] == 'wait_material'
                assert (await request('POST', '/jobs', json=dict(review_version=version, allow_role_projection=True))).json()['job_id'] == job.job_id
            await asyncio.sleep(.6)
            assert calls == before

    asyncio.run(run())
