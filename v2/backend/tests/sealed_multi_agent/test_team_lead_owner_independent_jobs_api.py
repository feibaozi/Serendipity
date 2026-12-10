"""Two real job coordinators overlap; an unknown E ticket does not halt F.

Only the terminal supplier is fixed. This proves engineering scheduling, not research.
"""
import asyncio
from collections import Counter
from contextlib import closing
from copy import deepcopy
import getpass
import json
import sqlite3
from threading import Event, Lock
from time import monotonic

import httpx

from app.api import research_lab as api, research_role_transport as transport, research_team_worker as worker
from app.main import create_app
from app.research_lab import project_closure, team_dispatch as dispatch, team_owner_work as owner
from app.research_lab.chain_budget import ResearchChain, TEAM_OBSERVATION_LIMITS
from test_research_lab_dialogue_u2 import env, ROUTE
from test_team_dispatch import sample_reply
from test_team_dispatch_summary import answer


E_QUESTION='银行与科技盘中联动：先核已审合成目录的解释边界。'
F_QUESTION='早段大额资金与日内表现：先核09:30–10:00信号及10:00至收盘口径的材料边界。'


def test_unknown_initial_e_owner_does_not_block_overlapping_independent_f_delivery(env,monkeypatch):
    root=env.ws.root
    questions={'E':E_QUESTION,'F':F_QUESTION}
    projects={key:env.f.create(question,env.d['dataset_id']) for key,question in questions.items()}
    for key,project in projects.items():
        ResearchChain(env.ws).create(project,TEAM_OBSERVATION_LIMITS,confirmed_by=getpass.getuser(),
            ttl_seconds=600,mode='live',team_authorization=('a' if key=='E' else 'b')*64)
    monkeypatch.setattr(transport.model_channel,'configured_route',lambda:ROUTE)
    monkeypatch.setattr(worker,'configured_route',lambda:ROUTE)
    e_entered,f_entered,release_e,release_f=Event(),Event(),Event(),Event()
    calls,lock=[],Lock()

    def send(route,messages,output,*,before_send,build_messages):
        before_send()
        slot=build_messages.__self__.purpose.split(':')[1]
        body=json.loads(messages[1]['content'])
        question=body['evidence']['question'] if slot=='summary' else body['question']
        case=next(key for key,value in questions.items() if value==question)
        with lock:
            calls.append((case,slot))
        if case=='E':
            assert slot=='owner_work' and body['stage_origin']['stage']=='lead'
            assert body['parent_step_binding'] is None and body['prior_progress']==[]
            e_entered.set()
            assert release_e.wait(60),'E actual send was never released by the overlap observer'
            raise OSError('Fixed E original initial-owner transport is unknown')
        if slot=='owner_work':
            assert body['stage_origin']['stage']=='lead' and body['parent_step_binding'] is None
            # This assertion is inside F's real send, before E is allowed to leave its send.
            assert e_entered.is_set() and not release_e.is_set(),'F started only after E had already parked'
            f_entered.set()
            assert release_f.wait(60),'F actual send was not released after E became unknown'
            raw=dict(business_decision=dict(initial_answer='先核材料能否表达早段信号和后续日内表现，尚未运行研究计算。',
                minimum_delivery='材料出处、字段口径及实际验证的缺项。',assignments=[dict(task_ref='scope',role='data',
                goal='核已审合成登记资料对早段主动净买卖与后续表现口径的支持范围。',
                completion_criteria='区分登记说明与实际观测，保留时点和覆盖缺项。',refs=sorted(body['materials']),depends_on=[])]))
        elif slot=='data':
            task=json.loads(json.loads(body['minimum_delivery'])['assignment'])
            assert task['kind']=='primary' and '早段主动净买卖' in task['goal']
            raw=sample_reply('data','dataset')
        elif slot=='summary':
            evidence=body['evidence']
            assert len(evidence['items'])==1 and evidence['peer_assistance']==[]
            assert evidence['lead_owner_receipt']['producer']['slot']=='owner_work'
            assert evidence['lead_owner_receipt']['application']['binding']==evidence['primary_publication']['binding']
            raw=answer(evidence,'wait_material')
        else:
            raise AssertionError('Unexpected slot for independent F: '+slot)
        return dict(content=json.dumps(raw),finish_reason='stop',usage=dict(prompt_tokens=10,completion_tokens=20))

    monkeypatch.setattr(transport.model_channel,'send_once',send)
    app=create_app()
    app.dependency_overrides[api.require_local_operator]=lambda:None

    async def request(key,method,suffix='',**kwargs):
        base=f'/api/v2/research-lab/projects/{projects[key]}/team-review'
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app),base_url='http://127.0.0.1') as client:
            return await client.request(method,base+suffix,**kwargs)

    def snapshot(key):
        _,_,version,path=worker.review.context(root,projects[key])
        with closing(sqlite3.connect(path.as_uri()+'?mode=ro',uri=True)) as db:
            db.execute('BEGIN')
            state=dispatch.status(db,version)
            return dict(state=state,notebook=dispatch.ws.view(db,state['notebook']),
                owners=owner.records(db,version),rows=dispatch._history(db,version))

    def receipts():
        with env.ws.connection(readonly=True) as db:
            return [dict(ticket=ticket,result=json.loads(result),wire=json.loads(wire),grant=json.loads(grant))
                for ticket,result,wire,grant in db.execute('SELECT r.request_key,r.result,r.input_document,g.document '
                    'FROM model_receipts r JOIN model_grants g USING(grant_id) ORDER BY r.rowid')]

    async def wait_job(key,wanted):
        deadline,previous=monotonic()+45,None
        while monotonic()<deadline:
            job,=worker.jobs(root,projects[key])
            view=snapshot(key)
            current=(job.state,job.stage,view['state']['head'],tuple(item['head'] for item in view['owners']))
            if current!=previous:
                previous,deadline=current,monotonic()+45
            if job.state in ('completed','needs_reconciliation','blocked','waiting'):
                assert job.state==wanted,(key,job.state,job.reason,calls)
                return job
            await asyncio.sleep(.1)
        raise AssertionError(('No expected durable job state',key,wanted,calls))

    async def run():
        async with app.router.lifespan_context(app):
            payloads={}
            for key in ('E','F'):
                payloads[key]=dict(review_version=(await request(key,'GET')).json()['review_version'],allow_role_projection=True)
            try:
                assert (await request('E','POST','/jobs',json=payloads['E'])).status_code==202
                assert await asyncio.to_thread(e_entered.wait,25),calls
                assert not release_e.is_set()
                assert (await request('F','POST','/jobs',json=payloads['F'])).status_code==202
                assert await asyncio.to_thread(f_entered.wait,25),('F send serialized behind E',calls)
                assert e_entered.is_set() and not release_e.is_set() and not release_f.is_set()
                # Both actual ModelAccess sends have entered while E's coordinator is still active.
                assert Counter(calls)==Counter({('E','owner_work'):1,('F','owner_work'):1})
                release_e.set()
                e_job=await wait_job('E','needs_reconciliation')
                before=deepcopy(snapshot('E'))
                e_record,=before['owners']
                assert e_record['state']=='claimed' and len(e_record['steps'])==1
                assert before['state']['phase']=='preparing' and before['state']['tasks']=={}
                assert before['state']['primary_publication'] is None and before['state']['first_reply'] is None
                e_receipt,=[item for item in receipts() if item['grant']['project_id']==projects['E']]
                assert e_receipt['result']['status']=='unknown'
                assert e_record['steps'][0]['ticket']==e_receipt['ticket']
                assert e_record['steps'][0]['result_binding'] is None and e_record['steps'][0]['receipt'] is None
                assert not release_f.is_set()
                release_f.set()
                f_job=await wait_job('F','completed')
                assert f_job.decision['action']=='wait_material'
                after=snapshot('F')
                assert after['state']['phase']=='primary_assigned'
                publications=[row for row in after['rows'] if row['event']['op']=='primary_publication']
                assert len(publications)==1 and publications[0]==after['state']['primary_publication']
                task,=after['state']['tasks'].values()
                assert task['kind']=='primary' and task['state']=='returned' and task['work_id'] in after['notebook']['work']
                public=(await request('F','GET')).json()
                assert public['summary']['next_step']=='wait_material' and not public['can_prepare_plan']
                assert snapshot('E')==before
                assert next(item for item in receipts() if item['ticket']==e_receipt['ticket'])==e_receipt
                stable=deepcopy(calls)
                jobs={'E':e_job,'F':f_job}
                for _ in range(2):
                    for key in ('E','F'):
                        assert (await request(key,'GET')).status_code==200
                        assert (await request(key,'POST','/jobs',json=payloads[key])).json()['job_id']==jobs[key].job_id
                await asyncio.sleep(.8)
                assert calls==stable and snapshot('E')==before
                all_receipts=receipts()
                assert len(all_receipts)==len({item['ticket'] for item in all_receipts})==4
                assert Counter(item['result']['status'] for item in all_receipts)==Counter(returned=3,unknown=1)
                assert Counter(calls)==Counter({('E','owner_work'):1,('F','owner_work'):1,('F','data'):1,('F','summary'):1})
                for key,project in projects.items():
                    assert worker.chain_budget.project_status(root,project)['chain']['usage']['compute_attempts']==0
                    assert not project_closure.status(root,project)['closed']
                with env.ws.connection(readonly=True) as db:
                    assert db.execute('SELECT count(*) FROM flow_v2_approvals').fetchone()[0]==0
                    assert db.execute('SELECT count(*) FROM flow_v2_starts').fetchone()[0]==0
                print('LEAD_OWNER_INDEPENDENT_EF '+json.dumps(dict(projects=projects,
                    jobs={key:dict(job_id=job.job_id,state=job.state) for key,job in jobs.items()},
                    e_unknown_ticket=e_receipt['ticket'],f_publication=publications[0]['binding'],
                    tickets=[dict(ticket=item['ticket'],status=item['result']['status'],project=item['grant']['project_id']) for item in all_receipts],
                    overlapped_actual_before_send=True,real_model_calls=0,actual_model_cost=0,formal_compute=0),ensure_ascii=False))
            finally:
                release_e.set()
                release_f.set()

    asyncio.run(run())
