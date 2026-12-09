"""A lead's explicit different approach creates one task, not a rewritten old ticket."""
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
from app.research_lab import project_closure, team_dispatch as dispatch
from app.research_lab.chain_budget import ResearchChain, TEAM_OBSERVATION_LIMITS
from test_research_lab_dialogue_u2 import env, ROUTE
from test_team_dispatch import sample_reply
from test_team_dispatch_summary import answer


def test_lead_successor_new_approach_redirects_only_unsent_method(env,monkeypatch):
    root=env.ws.root
    project=env.f.create('银行与科技盘中联动：核资料口径、可得性及限制，保留独立成果。',env.d['dataset_id'])
    ResearchChain(env.ws).create(project,TEAM_OBSERVATION_LIMITS,confirmed_by=getpass.getuser(),
        ttl_seconds=600,mode='live',team_authorization='8'*64)
    monkeypatch.setattr(transport.model_channel,'configured_route',lambda:ROUTE)
    monkeypatch.setattr(worker,'configured_route',lambda:ROUTE)
    calls=[]
    wires=[]
    replacements=[]
    method_inputs=[]
    summaries=[]
    original_task_ids=set()
    goal='核资料口径、可得性与限制'
    criteria='给出有出处的可答部分和缺口'
    approach='分别核对目录已知字段与目标所需字段，不再把目录存在当作观测已到货。'
    decision_use='只有目录时明确缺口，有可核字段时仅说明对应部分能答什么。'
    chosen=None
    def choose(body):
        nonlocal chosen
        if chosen is None:
            tasks=body['tasks']
            original_task_ids.update(task['task_id'] for task in tasks)
            method,=[task for task in tasks if task['role']=='method' and task['state']=='blocked']
            chosen=dict(action='replace_task',reason='保留同一研究目标，换一种核对办法，明确接续未派方法任务。',
                new_task=dict(role='data',goal=goal,completion_criteria=criteria,refs=['dataset'],depends_on=[],
                              approach=approach,decision_use=decision_use),
                redirects=[dict(task_id=method['task_id'],refs=['dataset'])])
        return deepcopy(chosen)
    def send(route,messages,output,*,before_send,build_messages):
        before_send()
        slot=build_messages.__self__.purpose.split(':')[1]
        body=json.loads(messages[1]['content'])
        calls.append(slot)
        wires.append(deepcopy(messages))
        if slot=='lead':
            raw=dict(initial_answer='核资料后审方法，独立留存。',minimum_delivery='口径、缺口和独立留存意见。',
                assignments=[dict(task_ref=role,role=role,goal=goal,completion_criteria=criteria,refs=['dataset'],
                                  depends_on=['data'] if role=='method' else []) for role in ('data','method','custodian')])
        elif slot=='data':
            raw=sample_reply('data','dataset')
            if calls.count('data')==1:
                raw['limits'][0].update(refs=['LOCAL_INITIAL_BAD_SCOPE'],text='LOCAL_INITIAL_REJECTED_TEXT')
            else:
                visible=json.dumps(messages,ensure_ascii=False)
                assert approach in visible and decision_use in visible
        elif slot=='custodian':
            raw=sample_reply('custodian','dataset')
        elif slot=='repair_data':
            raw=sample_reply('data','dataset')
            raw['limits'][0].update(refs=['DIFFERENT_INVALID_SCOPE'],text='仅换说明，未纠正合同')
        elif slot=='review_stalled':
            raw=choose(body)
            replacements.append(raw)
        elif slot=='repair_stalled_review':
            # Keep the future valid replacement; never change it to stop to bypass the missing feature.
            raw=choose(body['evidence'])
            replacements.append(raw)
        elif slot=='method':
            method_inputs.append(body)
            raw=sample_reply('method','dataset')
        else:
            assert slot=='summary'
            summaries.append(body['evidence'])
            raw=answer(body['evidence'],'wait_material')
        return dict(content=json.dumps(raw),finish_reason='stop',usage=dict(prompt_tokens=10,completion_tokens=20))
    monkeypatch.setattr(transport.model_channel,'send_once',send)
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
            deadline=monotonic()+15
            while monotonic()<deadline:
                job,=worker.jobs(root,project)
                if job.state in ('waiting','completed','blocked','needs_reconciliation'):
                    break
                await asyncio.sleep(.025)
            with closing(sqlite3.connect(worker.review.context(root,project)[3])) as db:
                state=dispatch.status(db,version)
                original=list(state['first_reply']['assignments'])
                source=next(task for task in original if task['role']=='data')
                method=next(task for task in original if task['role']=='method')
                custodian=next(task for task in original if task['role']=='custodian')
                successors=[task for key,task in state['tasks'].items() if key not in {item['task_id'] for item in original}]
                work=dispatch.ws.view(db,state['notebook'])['work']
                independent_work=state['tasks'][custodian['task_id']]['work_id']
            assert replacements and all(value['action']=='replace_task' for value in replacements)
            assert state['tasks'][custodian['task_id']]['state']=='returned' and independent_work in work
            assert len(successors)==1,dict(job=job.state,reason=job.reason,calls=Counter(calls),
                                          states={key:task['state'] for key,task in state['tasks'].items()})
            successor=successors[0]
            assert successor['task_id'] not in original_task_ids and successor['role']=='data'
            assert successor['goal']==source['goal']==goal and successor['completion_criteria']==criteria
            assert successor['state']=='returned' and successor['work_id'] in work
            assert state['tasks'][source['task_id']]['state']=='stopped'
            assert state['tasks'][source['task_id']]['work_id'] is None
            assert state['tasks'][method['task_id']]['depends_on']==[successor['task_id']]
            assert state['tasks'][method['task_id']]['state']=='returned'
            assert len(method_inputs)==1 and successor['work_id'] in json.dumps(method_inputs[0])
            assert successor['task_id'] in json.dumps(method_inputs[0])
            assert len(summaries)==1 and successor['task_id'] in {item['task_id'] for item in summaries[0]['items']}
            assert next(item for item in summaries[0]['items'] if item['task_id']==custodian['task_id'])['work_id']==independent_work
            assert calls.count('data')==2 and calls.count('repair_data')==calls.count('custodian')==calls.count('method')==1
            assert calls.count('review_stalled')==1 and job.state=='completed'
            before=list(calls)
            public=(await request('GET')).json()
            current={task['task_id']:task for task in public['tasks']}
            shown=current[successor['task_id']]
            assert shown['predecessor_task_id']==source['task_id']
            assert shown['creator_application']==successor['creator_application']
            assert shown['approach']==approach and shown['decision_use']==decision_use
            assert current[source['task_id']]['replaced_by']==successor['task_id']
            review,=public['stalled_reviews']
            assert review['decision']==chosen and review['successor_task_id']==successor['task_id']
            assert set(review['affected_task_ids'])=={source['task_id'],method['task_id']}
            assert set(review['affected_task_ids'])<=set(review['candidate_task_ids'])
            assert calls==before
            assert not project_closure.status(root,project)['closed']
            assert worker.chain_budget.project_status(root,project)['chain']['usage']['compute_attempts']==0
    asyncio.run(run())
