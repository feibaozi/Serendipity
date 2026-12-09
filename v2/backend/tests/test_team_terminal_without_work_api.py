"""A lead-authorized terminal branch with zero successful work still needs an honest summary."""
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
from app.research_lab import project_closure, team_dispatch as dispatch, team_rejection as rejection
from app.research_lab import team_stalled_review as stalled, team_workspace as workspace
from app.research_lab.chain_budget import ResearchChain, TEAM_OBSERVATION_LIMITS
from test_research_lab_dialogue_u2 import env, ROUTE
from test_team_dispatch import sample_reply


def test_lead_stops_only_primary_without_work_and_delivers_an_unresolved_summary(env, monkeypatch):
    root = env.ws.root
    question = '银行与科技盘中联动：先核查目录口径，保留资料缺口。'
    project = env.f.create(question, env.d['dataset_id'])
    ResearchChain(env.ws).create(project, TEAM_OBSERVATION_LIMITS, confirmed_by=getpass.getuser(),
        ttl_seconds=600, mode='live', team_authorization='6' * 64)
    monkeypatch.setattr(transport.model_channel, 'configured_route', lambda: ROUTE)
    monkeypatch.setattr(worker, 'configured_route', lambda: ROUTE)
    calls, decisions, summaries = [], [], []
    original_bad, private_marker = 'LOCAL_BAD_WITHOUT_WORK_REF', 'LOCAL_REJECTED_WITHOUT_WORK_TEXT'

    def send(route, messages, output, *, before_send, build_messages):
        before_send()
        slot = build_messages.__self__.purpose.split(':')[1]
        calls.append(slot)
        body = json.loads(messages[1]['content'])
        if slot == 'lead':
            raw = dict(initial_answer='先由数据职责核目录依据。', minimum_delivery='有据的目录口径和仍缺材料。', assignments=[
                dict(task_ref='scope', role='data', goal='核对目录支持的口径及资料缺口。',
                     completion_criteria='提交可核依据或明确不能回答的部分。', refs=['dataset'], depends_on=[])])
        elif slot == 'data':
            raw = sample_reply('data', 'dataset')
            raw['limits'][0].update(refs=[original_bad], text=private_marker)
        elif slot == 'repair_data':
            assert original_bad not in json.dumps(messages) and private_marker not in json.dumps(messages)
            raw = sample_reply('data', 'dataset')
            raw['limits'][0].update(refs=['ANOTHER_UNREGISTERED_WITHOUT_WORK_REF'], text='仅换说明，引用仍未通过。')
        elif slot == 'review_stalled':
            assert body['question'] == question
            task, = body['tasks']
            assert task['role'] == 'data' and task['state'] == 'failed' and task['returned'] is None
            raw = dict(action='stop_affected', reason='当前引用补正没有客观进展，停止此分支并保留未决交付。',
                       affected_task_ids=[task['task_id']])
            decisions.append(deepcopy(raw))
        else:
            assert slot == 'summary'
            evidence = body['evidence']
            summaries.append(deepcopy(evidence))
            item, = evidence['items']
            assert item['state'] == 'stopped' and item['work_id'] is None and item['reply'] is None
            review, = evidence['stalled_reviews']
            assert review['decision'] == decisions[0] and review['application']['kind'] == 'stalled_stop'
            assert original_bad not in json.dumps(messages) and private_marker not in json.dumps(messages)
            raw = dict(items=[dict(task_id=item['task_id'], work_id=None, role='data', outcome='unresolved',
                reason='未形成任何研究成果。', basis='普通返件和本人修订均未通过引用合同核验，负责人已停止该分支。')],
                next_step='wait_material', reason='当前只有合同拒因与停止决定，没有有效观测或方法成果；仍需核查可补证据或不同办法。',
                plan_selection=None, internal_check=None, exit_request=None)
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
            deadline = monotonic() + 14
            while monotonic() < deadline:
                job, = worker.jobs(root, project)
                if job.state in ('completed', 'blocked', 'waiting', 'needs_reconciliation'):
                    break
                await asyncio.sleep(.025)
            panel = (await request('GET')).json()
            with closing(sqlite3.connect(worker.review.context(root, project)[3])) as db:
                state = dispatch.status(db, version)
                task, = state['tasks'].values()
                notebook = workspace.view(db, state['notebook'])
                sent = next(row['event'] for row in dispatch._history(db, version) if row['event']['op'] == 'dispatch')
                family = rejection.replay(db, version, 'primary', transport.task_ticket(project, version, sent['request']))
                source = dict(stage='primary', request_binding=family['request_binding'],
                    terminal_result_binding=family['result']['binding'], terminal_status='no_progress')
                record = stalled.replay(db, version, source)
            with env.ws.connection() as db:
                receipts = [(row[0], json.loads(row[1])) for row in db.execute('SELECT request_key,result FROM model_receipts ORDER BY rowid')]
            assert family['status'] == 'no_progress' and len(family['claims']) == 1
            assert record['status'] == 'accepted' and record['decision'] == decisions[0] and record['application']
            assert task['state'] == 'stopped' and task.get('work_id') is None and not notebook['work']
            assert calls.count('data') == calls.count('repair_data') == calls.count('review_stalled') == 1
            assert all(raw['status'] == 'returned' for _, raw in receipts)
            assert len(receipts) == len({ticket for ticket, _ in receipts})
            assert not project_closure.status(root, project)['closed']
            assert worker.chain_budget.project_status(root, project)['chain']['usage']['compute_attempts'] == 0
            assert calls.count('summary') == 1, dict(job=job.state, reason=job.reason, calls=Counter(calls),
                dispatch=state['state'], task=task['state'], can_summarize=panel['can_summarize'],
                review_status=record['status'], original_ticket=transport.task_ticket(project, version, sent['request']),
                original_request_binding=sent['request']['binding'], application=record['application'])
            assert len(summaries) == 1 and job.state == 'completed'
            assert panel['summary']['next_step'] == 'wait_material' and panel['summary']['items'][0]['outcome'] == 'unresolved'
            assert panel['summary']['items'][0]['work_id'] is None
            assert not panel['can_prepare_plan'] and job.plan is None
            assert panel['summary'].get('exit_brief') is None
            assert len(receipts) == 5 and Counter(calls) == Counter(lead=1, data=1, repair_data=1, review_stalled=1, summary=1)
            before = list(calls)
            for _ in range(2):
                assert (await request('GET')).json()['summary'] == panel['summary']
                assert (await request('POST', '/jobs', json=submit)).json()['job_id'] == job.job_id
            await asyncio.sleep(.6)
            assert calls == before

    asyncio.run(run())
