import asyncio
from contextlib import closing
from copy import deepcopy
import getpass
import json
import sqlite3
import httpx
import pytest
from test_research_lab_dialogue_u2 import env, ROUTE, quote, grant, invoke
from test_team_dispatch import sample_reply
from test_team_dispatch_summary import answer
from app.main import create_app
from app.api import research_team_worker as worker,research_role_transport as tr
from app.research_lab import team_owner_work as owner
from app.research_lab.chain_budget import ResearchChain, TEAM_OBSERVATION_LIMITS


def test_rejected_owner_revises_original_work_then_reads_latest_private_note(env,monkeypatch):
    project=env.client.post('/projects',json={'original_text':env.p['original_text']}).json()['project_id']
    assert invoke(env,project,grant(env,project,quote(env,project))).status_code==200
    alignment=env.client.get('/projects/'+project+'/intent-alignment').json()['proposal']
    assert env.client.post('/projects/'+project+'/intent-confirmations',json=dict(expected_epoch=0,
        **alignment,minimum_delivery='Report current metadata scope.',confirm_intent=True)).status_code==200
    ResearchChain(env.ws).create(project,TEAM_OBSERVATION_LIMITS,confirmed_by=getpass.getuser(),ttl_seconds=600,
                                 mode='live',team_authorization='a'*64,role_design=True)
    monkeypatch.setattr(tr.model_channel,'configured_route',lambda:deepcopy(ROUTE))
    monkeypatch.setattr(worker,'configured_route',lambda:deepcopy(ROUTE))
    packets=[]
    other_inputs=[]
    private=['First private owner assessment','Second private owner assessment']
    def fixed(route,messages,output,*,before_send,build_messages,native_request=False):
        before_send()
        purpose=build_messages.__self__.purpose.split(':')[1]
        body=json.loads(messages[1]['content'])
        if purpose=='owner_work' and body['stage_origin']['stage']=='lead':
            n=len(packets)
            packets.append(body)
            if n==2:
                raw=dict(task_progress=dict(summary=private[1],next_action='continue'))
            elif n<2:
                raw=dict(task_progress=dict(summary=('rejected original' if n==0 else private[n-1]),
                    unresolved='Coverage needs an independent data check.',evidence_refs=['_question'],
                    next_action=('invalid' if n==0 else 'continue')))
            else:
                assert n==3
                raw=dict(business_decision=dict(initial_answer='Inspect metadata.',
                    minimum_delivery=body['current_business_request']['minimum_delivery'],
                    assignments=[dict(task_ref='source',role='data',goal='Report metadata scope.',
                        completion_criteria='Scope and limitations.',refs=sorted(body['material_directory']),
                        depends_on=[],method_delivery=None)]))
        elif purpose=='data':
            other_inputs.append(body)
            raw=sample_reply('data','_question',env.p['original_text'])
        else:
            assert purpose=='owner_work'
            raw=dict(business_decision=answer(body['current_business_request']['evidence'],'stop_round'))
        return dict(content=json.dumps(raw),finish_reason='stop',usage=None)
    monkeypatch.setattr(tr.model_channel,'send_once',fixed)
    async def run():
        app=create_app()
        async with app.router.lifespan_context(app),httpx.AsyncClient(transport=httpx.ASGITransport(app=app),
                base_url='http://127.0.0.1') as client:
            base=f'/api/v2/research-lab/projects/{project}/team-review'
            version=(await client.get(base)).json()['review_version']
            response=await client.post(base+'/jobs',json=dict(review_version=version,allow_role_projection=True))
            assert response.status_code==202,response.text
            for _ in range(1200):
                jobs=worker.jobs(env.ws.root,project)
                if jobs[0].state=='completed':
                    break
                await asyncio.sleep(.05)
            assert jobs[0].state=='completed',(jobs,len(packets))
        path=worker.review.context(env.ws.root,project)[3]
        with closing(sqlite3.connect(path.resolve().as_uri()+'?mode=ro',uri=True)) as db:
            key=db.execute("SELECT task FROM workspace_note_heads WHERE role='lead'").fetchone()[0]
            steps=owner.replay(db,version,key)['steps']
            assert [s['status'] for s in steps]==['rejected','accepted','accepted','accepted']
            assert steps[1]['packet']['repair_context']['result_binding']==steps[0]['result_binding']
            assert all(s['packet']['owner_work_id']==key for s in steps)
            note=owner.current_note(db,version,key,project=project)
            assert note['progress']['summary']==private[1] and note['previous_progress']
            assert steps[2]['raw']==dict(task_progress=dict(summary=private[1],next_action='continue'))
            assert 'allow_note_changes' not in steps[1]['packet']
            with pytest.raises(ValueError):
                owner._parse(steps[1]['packet'],steps[2]['raw'])
            assert steps[2]['packet']['allow_note_changes'] is True
            assert steps[2]['packet']['schema']['$defs']['ProgressAction']['properties']['task_progress']['required']==['next_action']
            with pytest.raises(ValueError):
                owner._parse(steps[2]['packet'],dict(task_progress=dict(summary='missing next action')))
            assert note['progress']['unresolved']==steps[1]['receipt']['value']['unresolved']
            assert note['progress']['evidence_refs']==['_question']
            assert list(note['evidence_versions'])==['_question']
            with pytest.raises(ValueError):
                owner.current_note(db,version,key,project='unrelated')
        assert len(packets[-1]['prior_progress'])==1
        assert private[1] in json.dumps(packets[-1]['prior_progress'])
        assert private[0] not in json.dumps(packets[-1]['prior_progress'])
        assert other_inputs and all(value not in json.dumps(other_inputs) for value in private)
    asyncio.run(run())

