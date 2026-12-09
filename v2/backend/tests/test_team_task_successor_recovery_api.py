"""Normal successor recovery and unknown transport, using only fixed final LLM replies."""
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
from app.research_lab import project_closure, team_dispatch as dispatch, specialist_rounds
from app.research_lab.chain_budget import ResearchChain, TEAM_OBSERVATION_LIMITS
from test_research_lab_dialogue_u2 import env, ROUTE
from test_team_dispatch import sample_reply
from test_team_dispatch_summary import answer


@pytest.mark.parametrize('outcome',['paid_before_intake','unknown'])
def test_successor_original_review_receipt_recovery_is_single_publication(env,monkeypatch,outcome):
    root=env.ws.root
    project=env.f.create('银行与科技盘中联动：核资料口径、可得性及限制，保留独立留存。',env.d['dataset_id'])
    ResearchChain(env.ws).create(project,TEAM_OBSERVATION_LIMITS,confirmed_by=getpass.getuser(),
        ttl_seconds=600,mode='live',team_authorization='8'*64)
    monkeypatch.setattr(transport.model_channel,'configured_route',lambda:ROUTE)
    monkeypatch.setattr(worker,'configured_route',lambda:ROUTE)
    calls=[]
    method_inputs=[]
    summaries=[]
    readbacks=[]
    fault=Event()
    parked=Event()
    selected=None
    goal='核资料口径、可得性与限制'
    criteria='保留有据可答部分和缺口'
    approach='分别列出已知字段和所需字段，只提交当前材料支持的口径与缺口。'
    decision_use='据字段覆盖判断可回答哪部分，不能推断未提供的真实观察。'
    def send(route,messages,output,*,before_send,build_messages):
        nonlocal selected
        before_send()
        slot=build_messages.__self__.purpose.split(':')[1]
        body=json.loads(messages[1]['content'])
        calls.append(slot)
        if slot=='lead':
            raw=dict(initial_answer='先核资料后审方法，独立保留留存意见。',minimum_delivery='有据口径、缺口与留存意见。',
                assignments=[dict(task_ref=role,role=role,goal=goal,completion_criteria=criteria,refs=['dataset'],
                    depends_on=['data'] if role=='method' else []) for role in ('data','method','custodian')])
        elif slot=='data':
            raw=sample_reply('data','dataset')
            if calls.count('data')==1:
                raw['limits'][0].update(refs=['LOCAL_ORIGINAL_INVALID_SCOPE'],text='LOCAL_ORIGINAL_REJECTED_REPLY')
            else:
                visible=json.dumps(messages,ensure_ascii=False)
                assert approach in visible and decision_use in visible
        elif slot=='custodian':
            raw=sample_reply('custodian','dataset')
        elif slot=='repair_data':
            raw=sample_reply('data','dataset')
            raw['limits'][0].update(refs=['OTHER_UNREGISTERED_SCOPE'],text='只换说明仍未纠正引用')
        elif slot=='review_stalled':
            if outcome=='unknown':
                raise OSError('Fixed interruption after the original replacement send began')
            method,=[task for task in body['tasks'] if task['role']=='method' and task['state']=='blocked']
            selected=dict(action='replace_task',reason='保持目标和材料，采用具体不同办法并接续未派方法。',
                new_task=dict(role='data',goal=goal,completion_criteria=criteria,refs=['dataset'],depends_on=[],
                              approach=approach,decision_use=decision_use),
                redirects=[dict(task_id=method['task_id'],refs=['dataset'])])
            raw=deepcopy(selected)
        elif slot=='method':
            method_inputs.append(body)
            raw=sample_reply('method','dataset')
        else:
            assert slot=='summary'
            summaries.append(body['evidence'])
            raw=answer(body['evidence'],'wait_material')
        return dict(content=json.dumps(raw),finish_reason='stop',usage=dict(prompt_tokens=10,completion_tokens=20))
    monkeypatch.setattr(transport.model_channel,'send_once',send)
    review=transport._Provider.review_stalled
    def after_paid(provider,packet,ticket):
        raw=review(provider,packet,ticket)
        if provider.project==project and outcome=='paid_before_intake' and not fault.is_set():
            fault.set()
            raise worker.review.RoleReceiptPending('Fixed returned replacement receipt before local intake')
        return raw
    monkeypatch.setattr(transport._Provider,'review_stalled',after_paid)
    known=transport._Provider.known_stalled_review
    def track_read(provider,packet,ticket):
        raw=known(provider,packet,ticket)
        if provider.project==project and provider.route is None:
            readbacks.append((ticket,raw is not None))
        return raw
    monkeypatch.setattr(transport._Provider,'known_stalled_review',track_read)
    mark=worker._mark
    def track_park(work_root,row,state,*args,**kwargs):
        result=mark(work_root,row,state,*args,**kwargs)
        if row['project_id']==project and state=='needs_reconciliation':
            parked.set()
        return result
    monkeypatch.setattr(worker,'_mark',track_park)
    app=create_app()
    app.dependency_overrides[api.require_local_operator]=lambda:None
    url=f'/api/v2/research-lab/projects/{project}/team-review'
    async def request(method,suffix='',**kwargs):
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app),base_url='http://127.0.0.1') as client:
            return await client.request(method,url+suffix,**kwargs)
    async def run():
        async with app.router.lifespan_context(app):
            version=(await request('GET')).json()['review_version']
            submit=dict(review_version=version,allow_role_projection=True)
            assert (await request('POST','/jobs',json=submit)).status_code==202
            assert await asyncio.to_thread(parked.wait,12),calls
            deadline=monotonic()+16
            while monotonic()<deadline:
                job,=worker.jobs(root,project)
                if (outcome=='unknown' and job.state=='needs_reconciliation'
                        or outcome=='paid_before_intake' and job.state in ('completed','blocked','waiting')):
                    break
                await asyncio.sleep(.025)
            with closing(sqlite3.connect(worker.review.context(root,project)[3])) as db:
                rows=dispatch._history(db,version)
                state=dispatch.status(db,version)
                originals=state['first_reply']['assignments']
                by_role={task['role']:task['task_id'] for task in originals}
                record,=worker.review._stalled_records(db,version)
                publications=[row for row in rows if row['event']['op']=='task_replaced']
                journal=specialist_rounds.history(db,dispatch.ws._subject(state['notebook']))
                items=[row for row in journal if row['event']['op']=='add_item' and 'predecessor_task_id' in row['event']]
                new_tasks=[task for key,task in state['tasks'].items() if key not in by_role.values()]
                independent=state['tasks'][by_role['custodian']]
            assert independent['state']=='returned' and independent['work_id']
            assert calls.count('lead')==calls.count('repair_data')==calls.count('custodian')==calls.count('review_stalled')==1
            if outcome=='unknown':
                assert job.state=='needs_reconciliation' and record['status']=='claimed' and record['application'] is None
                assert not publications and not items and not new_tasks and not summaries
                assert calls.count('data')==1 and 'method' not in calls
                assert state['tasks'][by_role['data']]['state']=='failed'
                assert state['tasks'][by_role['method']]['state']=='blocked'
            else:
                assert fault.is_set() and job.state=='completed',(job.state,job.reason,calls)
                assert record['status']=='accepted' and record['raw']==selected
                assert (record['ticket'],True) in readbacks
                assert len(publications)==len(items)==len(new_tasks)==1
                publication=publications[0]
                successor=new_tasks[0]
                assert record['application']==dict(kind='task_replaced',binding=publication['binding'])
                assert publication['event']['item_binding']==items[0]['binding']
                assert len(publication['event']['redirects'])==1
                redirect=publication['event']['redirects'][0]
                assert redirect['task_id']==by_role['method'] and redirect['old_depends_on']==[by_role['data']]
                assert redirect['depends_on']==[successor['task_id']]
                assert successor['state']=='returned' and state['tasks'][by_role['method']]['state']=='returned'
                assert len(method_inputs)==len(summaries)==1
                assert successor['task_id'] in json.dumps(method_inputs[0]) and successor['work_id'] in json.dumps(method_inputs[0])
                assert calls.count('data')==2 and calls.count('method')==calls.count('summary')==1
            before=list(calls)
            for _ in range(2):
                assert (await request('GET')).status_code==200
                notified=await request('POST','/jobs',json=submit)
                assert notified.json()['job_id']==job.job_id
            await asyncio.sleep(.8)
            assert calls==before
            with env.ws.connection() as db:
                receipts=[dict(ticket=row[0],result=json.loads(row[1]),purpose=json.loads(row[2])['purpose'])
                          for row in db.execute('SELECT r.request_key,r.result,g.document FROM model_receipts r JOIN model_grants g USING(grant_id) ORDER BY r.rowid')]
            assert len(receipts)==len({item['ticket'] for item in receipts})==(5 if outcome=='unknown' else 8)
            original_review,=[item for item in receipts if item['purpose']=='precompute_team:review_stalled']
            assert original_review['ticket']==record['ticket']
            assert original_review['result']['status']==('unknown' if outcome=='unknown' else 'returned')
            assert sum(item['result']['status']=='unknown' for item in receipts)==int(outcome=='unknown')
            assert not project_closure.status(root,project)['closed']
            assert worker.chain_budget.project_status(root,project)['chain']['usage']['compute_attempts']==0
            print('SUCCESSOR_RECOVERY_EVIDENCE '+json.dumps(dict(outcome=outcome,job=job.state,
                publication_count=len(publications),item_count=len(items),redirect_count=sum(len(row['event']['redirects']) for row in publications),
                independent_work=independent['work_id'],receipts=[dict(ticket=item['ticket'][:12],slot=item['purpose'],status=item['result']['status'],usage=item['result']['usage']) for item in receipts]),ensure_ascii=False))
    asyncio.run(run())
