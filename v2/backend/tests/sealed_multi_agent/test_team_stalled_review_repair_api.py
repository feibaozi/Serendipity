"""A rejected lead stalled decision must return to that lead under a new paid claim."""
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
from app.research_lab import project_closure, team_dispatch as dispatch, team_rejection as rejection
from app.research_lab.chain_budget import ResearchChain, TEAM_OBSERVATION_LIMITS
from test_research_lab_dialogue_u2 import env, ROUTE
from test_team_dispatch import sample_reply
from test_team_dispatch_summary import answer


@pytest.mark.parametrize('outcome',['normal','paid_before_intake','unknown'])
def test_rejected_stalled_lead_decision_returns_to_its_original_author(env,monkeypatch,outcome):
    root=env.ws.root
    project=env.f.create('银行与科技盘中联动：保留受阻分支、独立成果及处置出处。',env.d['dataset_id'])
    ResearchChain(env.ws).create(project,TEAM_OBSERVATION_LIMITS,confirmed_by=getpass.getuser(),
        ttl_seconds=600,mode='live',team_authorization='8'*64)
    monkeypatch.setattr(transport.model_channel,'configured_route',lambda:ROUTE)
    monkeypatch.setattr(worker,'configured_route',lambda:ROUTE)
    calls=[]
    original_decisions=[]
    repaired_decisions=[]
    summaries=[]
    interrupted=Event()
    def send(route,messages,output,*,before_send,build_messages):
        before_send()
        slot=build_messages.__self__.purpose.split(':')[1]
        body=json.loads(messages[1]['content'])
        calls.append(slot)
        if slot=='lead':
            raw=dict(initial_answer='目录核对后审方法，独立留存。',minimum_delivery='口径、缺口与留存意见。',
                assignments=[dict(task_ref=role,role=role,goal='核对登记资料边界',completion_criteria='保留依据与未决项',
                    refs=['dataset'],depends_on=['data'] if role=='method' else []) for role in ('data','method','custodian')])
        elif slot in ('data','custodian'):
            raw=sample_reply(slot,'dataset')
            if slot=='data':
                raw['limits'][0].update(refs=['LOCAL_BAD_PRIMARY_SCOPE'],text='LOCAL_BAD_PRIMARY_TEXT')
        elif slot=='repair_data':
            raw=sample_reply('data','dataset')
            raw['limits'][0].update(refs=['ANOTHER_UNKNOWN_SCOPE'],text='仍未纠正引用，只换说明')
        elif slot=='review_stalled':
            raw=dict(action='stop_affected',reason='LOCAL_BAD_LEAD_DECISION_TEXT',
                     affected_task_ids=['LOCAL_UNREGISTERED_AFFECTED_TASK'])
            original_decisions.append(raw)
        elif slot=='repair_stalled_review':
            wire=json.dumps(messages)
            assert 'LOCAL_UNREGISTERED_AFFECTED_TASK' not in wire and 'LOCAL_BAD_LEAD_DECISION_TEXT' not in wire
            if outcome=='unknown':
                raise OSError('Controlled original stalled repair transport interruption')
            affected=[task['task_id'] for task in body['evidence']['tasks']
                      if task['role'] in ('data','method') and task['state'] in ('failed','blocked')]
            assert len(affected)==2
            raw=dict(action='stop_affected',reason='只停止受阻两分支，保留独立留存成果与研究缺口。',affected_task_ids=affected)
            repaired_decisions.append(raw)
        else:
            assert slot=='summary'
            summaries.append(body['evidence'])
            raw=answer(body['evidence'],'wait_material')
        return dict(content=json.dumps(raw),finish_reason='stop',usage=dict(prompt_tokens=10,completion_tokens=20))
    monkeypatch.setattr(transport.model_channel,'send_once',send)
    original_repair=transport._Provider.repair_stalled_review
    def stop_after_paid(provider,packet,ticket):
        value=original_repair(provider,packet,ticket)
        if outcome=='paid_before_intake' and not interrupted.is_set():
            interrupted.set()
            raise worker.review.RoleReceiptPending('Controlled stop after paid stalled correction before intake')
        return value
    monkeypatch.setattr(transport._Provider,'repair_stalled_review',stop_after_paid)
    app=create_app()
    app.dependency_overrides[api.require_local_operator]=lambda:None
    url=f'/api/v2/research-lab/projects/{project}/team-review'
    async def request(method,suffix='',**kwargs):
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app),base_url='http://127.0.0.1') as client:
            return await client.request(method,url+suffix,**kwargs)
    async def run():
        async with app.router.lifespan_context(app):
            version=(await request('GET')).json()['review_version']
            assert (await request('POST','/jobs',json=dict(review_version=version,allow_role_projection=True))).status_code==202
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
                record,=worker.review._stalled_records(db,version)
                assert record['raw']==original_decisions[0]
                origin_key=record['source']['request_binding']
                family=rejection.replay(db,version,'primary',origin_key)
                work=dispatch.ws.view(db,state['notebook'])['work'][by_role['custodian']['work_id']]
            assert family['status']=='no_progress'
            assert by_role['custodian']['state']=='returned' and work['role']=='custodian'
            assert calls.count('data')==calls.count('repair_data')==calls.count('custodian')==calls.count('review_stalled')==1
            assert 'method' not in calls
            if 'repair_stalled_review' not in calls:
                assert job.state=='waiting' and record['status']=='rejected' and record['application'] is None
                assert by_role['data']['state']=='failed' and by_role['method']['state']=='blocked'
            assert 'repair_stalled_review' in calls,dict(job=job.state,reason=job.reason,calls=Counter(calls),review=record['status'])
            assert not project_closure.status(root,project)['closed']
            assert worker.chain_budget.project_status(root,project)['chain']['usage']['compute_attempts']==0
            if outcome=='unknown':
                with closing(sqlite3.connect(worker.review.context(root,project)[3])) as db:
                    correction=rejection.replay(db,version,'stalled_review',record['claim']['binding'])
                assert correction['status']=='claimed' and record['status']=='rejected' and record['application'] is None
                assert job.state=='needs_reconciliation' and 'summary' not in calls and not repaired_decisions
                assert by_role['data']['state']=='failed' and by_role['method']['state']=='blocked'
                with env.ws.connection() as db:
                    receipts=[(row[0],json.loads(row[1])) for row in db.execute('SELECT request_key,result FROM model_receipts')]
                assert len(receipts)==len({ticket for ticket,_ in receipts})==6
                assert len([value for _,value in receipts if value['status']=='unknown'])==1
                before=list(calls)
                for _ in range(2):
                    assert (await request('GET')).status_code==200
                    assert (await request('POST','/jobs',json=dict(review_version=version,allow_role_projection=True))).json()['job_id']==job.job_id
                await asyncio.sleep(.7)
                assert calls==before
                return
            assert len(repaired_decisions)==1 and record['effective_raw']==repaired_decisions[0]
            assert record['effective_producer']['slot']=='repair_stalled_review' and record['repair_binding']
            assert by_role['data']['state']==by_role['method']['state']=='stopped'
            assert job.state=='completed' and len(summaries)==1
            if outcome=='paid_before_intake':
                assert interrupted.is_set()
            assert by_role['custodian']['work_id']==work['id']
            with env.ws.connection() as db:
                receipts=[(row[0],json.loads(row[1])) for row in db.execute('SELECT request_key,result FROM model_receipts')]
            assert len(receipts)==len({ticket for ticket,_ in receipts})==7
            assert all(value['status']=='returned' for _,value in receipts)
            assert not project_closure.status(root,project)['closed']
            assert worker.chain_budget.project_status(root,project)['chain']['usage']['compute_attempts']==0
    asyncio.run(run())
