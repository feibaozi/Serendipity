"""A real primary no-progress result must reach the lead, without another role retry."""
import asyncio
from collections import Counter
from contextlib import closing
import getpass
import json
import sqlite3
from time import monotonic
from threading import Event

import httpx
import pytest

from app.api import research_lab as api, research_role_transport as transport, research_team_worker as worker
from app.main import create_app
from app.research_lab import project_closure, team_dispatch as dispatch, team_rejection as rejection, team_stalled_review as stalled
from app.research_lab.chain_budget import ResearchChain, TEAM_OBSERVATION_LIMITS
from test_research_lab_dialogue_u2 import env, ROUTE
from test_team_dispatch import sample_reply
from test_team_dispatch_summary import answer


@pytest.mark.parametrize('outcome', ['normal', 'paid_before_intake', 'unknown'])
def test_primary_no_progress_reaches_lead_and_preserves_independent_work(env,monkeypatch,outcome):
    root=env.ws.root
    project=env.f.create('银行与科技盘中联动：保留目录限制与独立留存意见。',env.d['dataset_id'])
    ResearchChain(env.ws).create(project,TEAM_OBSERVATION_LIMITS,confirmed_by=getpass.getuser(),
        ttl_seconds=600,mode='live',team_authorization='8'*64)
    monkeypatch.setattr(transport.model_channel,'configured_route',lambda:ROUTE)
    monkeypatch.setattr(worker,'configured_route',lambda:ROUTE)
    calls=[]
    decisions=[]
    summaries=[]
    interrupted=Event()
    def send(route,messages,output,*,before_send,build_messages):
        before_send()
        slot=build_messages.__self__.purpose.split(':')[1]
        body=json.loads(messages[1]['content'])
        calls.append(slot)
        if slot=='lead':
            raw=dict(initial_answer='目录核对后审方法，独立保留留存意见。',minimum_delivery='口径、缺口和留存意见。',
                assignments=[dict(task_ref=role,role=role,goal='核对当前资料范围',completion_criteria='保留出处和未决项',
                                  refs=['dataset'],depends_on=['data'] if role=='method' else [])
                             for role in ('data','method','custodian')])
        elif slot in ('data','custodian'):
            raw=sample_reply(slot,'dataset')
            if slot=='data':
                raw['limits'][0].update(refs=['LOCAL_BAD_STALLED_REF'],text='LOCAL_REJECTED_STALLED_TEXT')
        elif slot=='repair_data':
            assert 'LOCAL_BAD_STALLED_REF' not in json.dumps(messages)
            raw=sample_reply('data','dataset')
            raw['limits'][0].update(refs=['DIFFERENT_UNREGISTERED_REF'],text='仅换说明仍未纠正来源')
        elif slot=='review_stalled':
            # The fixed lead chooses from the received current facts; no event is written by the test.
            assert 'LOCAL_BAD_STALLED_REF' not in json.dumps(messages)
            assert 'LOCAL_REJECTED_STALLED_TEXT' not in json.dumps(messages)
            if outcome=='unknown':
                raise OSError('Controlled interruption of original stalled review transport')
            affected=[task['task_id'] for task in body['tasks'] if task['role'] in ('data','method')
                      and task['state'] in ('failed','blocked')]
            assert len(affected)==2
            raw=dict(action='stop_affected',reason='当前引用补正没有实质进展，停止相关两分支，保留独立成果和缺口。',
                     affected_task_ids=affected)
            decisions.append(raw)
        else:
            assert slot=='summary'
            summaries.append(body['evidence'])
            raw=answer(body['evidence'],'wait_material')
        return dict(content=json.dumps(raw),finish_reason='stop',usage=dict(prompt_tokens=10,completion_tokens=20))
    monkeypatch.setattr(transport.model_channel,'send_once',send)
    original_review=transport._Provider.review_stalled
    def stop_after_paid(provider,packet,ticket):
        value=original_review(provider,packet,ticket)
        if outcome=='paid_before_intake' and not interrupted.is_set():
            interrupted.set()
            raise worker.review.RoleReceiptPending('Controlled stop after paid lead review before application')
        return value
    monkeypatch.setattr(transport._Provider,'review_stalled',stop_after_paid)
    app=create_app()
    app.dependency_overrides[api.require_local_operator]=lambda:None
    url=f'/api/v2/research-lab/projects/{project}/team-review'
    async def request(method,suffix='',**kwargs):
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app),base_url='http://127.0.0.1') as client:
            return await client.request(method,url+suffix,**kwargs)
    async def run():
        async with app.router.lifespan_context(app):
            version=(await request('GET')).json()['review_version']
            submitted=await request('POST','/jobs',json=dict(review_version=version,allow_role_projection=True))
            assert submitted.status_code==202
            deadline=monotonic()+12
            while monotonic()<deadline:
                job,=worker.jobs(root,project)
                if job.state in ('waiting','completed','blocked','needs_reconciliation') and not (
                        outcome=='paid_before_intake' and job.state=='needs_reconciliation'):
                    break
                await asyncio.sleep(.025)
            with closing(sqlite3.connect(worker.review.context(root,project)[3])) as db:
                state=dispatch.status(db,version)
                by_role={task['role']:task for task in state['tasks'].values()}
                original=next(row['event'] for row in dispatch._history(db,version)
                              if row['event']['op']=='dispatch' and row['event']['task_id']==by_role['data']['task_id'])
                family=rejection.replay(db,version,'primary',transport.task_ticket(project,version,original['request']))
                errors=[row['event'] for row in dispatch._history(db,version)
                        if row['event']['op']=='collect' and row['event'].get('rejected_reply')]
                independent_work=by_role['custodian']['work_id']
            assert family['status']=='no_progress' and len(family['claims'])==1
            assert errors[0]['rejected_reply']['limits'][0]['refs']==['LOCAL_BAD_STALLED_REF']
            assert by_role['custodian']['state']=='returned' and independent_work
            assert calls.count('data')==calls.count('repair_data')==calls.count('custodian')==1
            assert 'method' not in calls
            if 'review_stalled' not in calls:
                assert job.state=='waiting' and by_role['data']['state']=='failed' and by_role['method']['state']=='blocked'
            assert 'review_stalled' in calls,dict(job=job.state,reason=job.reason,calls=Counter(calls),
                                                data=by_role['data']['state'],method=by_role['method']['state'])
            with env.ws.connection() as ledger:
                receipts=[(row[0],json.loads(row[1])) for row in ledger.execute('SELECT request_key,result FROM model_receipts')]
            with closing(sqlite3.connect(worker.review.context(root,project)[3])) as db:
                record,=worker.review._stalled_records(db,version)
            assert len(receipts)==len({key for key,_ in receipts})
            if outcome=='unknown':
                assert job.state=='needs_reconciliation' and record['status']=='claimed' and record['application'] is None
                assert len(receipts)==5 and len([value for _,value in receipts if value['status']=='unknown'])==1
                assert by_role['data']['state']=='failed' and by_role['method']['state']=='blocked'
                assert 'summary' not in calls and not decisions
                before=list(calls)
                for _ in range(2):
                    assert (await request('GET')).status_code==200
                    assert (await request('POST','/jobs',json=dict(review_version=version,allow_role_projection=True))).json()['job_id']==job.job_id
                await asyncio.sleep(.7)
                assert calls==before
                return
            assert calls.count('review_stalled')==1 and len(decisions)==1
            assert by_role['data']['state']==by_role['method']['state']=='stopped'
            assert job.state=='completed' and len(receipts)==6 and all(value['status']=='returned' for _,value in receipts)
            assert calls.count('summary')==1 and record['status']=='accepted'
            assert summaries[0]['stalled_reviews']==[dict(source=record['source'],claim_binding=record['claim']['binding'],
                decision=record['decision'],producer=record['producer'],application=record['application'])]
            if outcome=='paid_before_intake':
                assert interrupted.is_set()
            assert not project_closure.status(root,project)['closed']
            assert worker.chain_budget.project_status(root,project)['chain']['usage']['compute_attempts']==0
    asyncio.run(run())
