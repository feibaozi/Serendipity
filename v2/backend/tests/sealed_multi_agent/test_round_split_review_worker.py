"""A new owner episode reviews then assigns after an older owner's applied question."""
import asyncio,getpass,json
from copy import deepcopy
from time import monotonic
import httpx
from app.api import research_role_transport as transport,research_team_worker as worker
from app.main import create_app
from app.research_lab import specialist_rounds,team_research_rounds as rounds
from app.research_lab.chain_budget import ResearchChain,TEAM_OBSERVATION_LIMITS
from test_research_lab_dialogue_u2 import env,ROUTE,quote,grant,invoke
from test_team_dispatch import sample_reply
from test_team_dispatch_summary import answer
from test_library_metadata import metadata
from test_owner_library_context import install


def test_material_question_capability_arrival_grouped_review_then_successor_round(env,monkeypatch,metadata):
    e=env;project=e.client.post('/projects',json={'original_text':e.p['original_text']}).json()['project_id']
    assert invoke(e,project,grant(e,project,quote(e,project))).status_code==200
    alignment=e.client.get('/projects/'+project+'/intent-alignment').json()
    assert e.client.post('/projects/'+project+'/intent-confirmations',json=dict(expected_epoch=0,
        **alignment['proposal'],minimum_delivery='A supported scope decision.',confirm_intent=True)).status_code==200
    ResearchChain(e.ws).create(project,TEAM_OBSERVATION_LIMITS,confirmed_by=getpass.getuser(),ttl_seconds=600,
        mode='live',team_authorization='a'*64,role_design=True)
    monkeypatch.setattr(transport.model_channel,'configured_route',lambda:deepcopy(ROUTE))
    monkeypatch.setattr(worker,'configured_route',lambda:deepcopy(ROUTE))
    calls=[]
    request=dict(kind='material',question='Which local material can establish the missing coverage?',
        reason='The visible catalogue does not establish full coverage.',refs=['_question'],
        impact='Decide whether a further check is possible.',scope='Local research coverage only; no formal computation')
    def sender(route,messages,output,*,before_send,build_messages,native_request=False):
        before_send();assert not native_request
        purpose=build_messages.__self__.purpose.split(':')[1];packet=json.loads(messages[1]['content'])
        stage=packet['stage_origin']['stage'] if purpose=='owner_work' else None;calls.append((purpose,stage))
        if stage=='lead':raw=dict(business_decision=dict(initial_answer='Check scope.',minimum_delivery=packet['current_business_request']['minimum_delivery'],
            assignments=[dict(task_ref=role,role=role,goal='Report the supported scope.',completion_criteria='Preserve limitations.',
                refs=sorted(packet['material_directory']),depends_on=[],method_delivery=None) for role in ('display','challenge')]))
        elif stage=='summary':
            evidence=packet['current_business_request']['evidence']
            if len(evidence['items'])>2:raw=dict(business_decision=answer(evidence,'stop_round'))
            elif packet.get('prior_reviews'):
                raw=dict(assign_work=dict(reason='Use the actual reviewed scope to check the newly available local capability.',continuation=None,
                    tasks=[dict(task_ref='remaining',role='data',goal='Check the remaining local capability boundary.',
                        completion_criteria='Return supported coverage or a documented blocker.',refs=sorted(packet['material_directory']),
                        depends_on=[],method_delivery=None)]))
            elif evidence.get('platform_capability_reassessments'):
                raw=dict(review_work=dict(items=answer(evidence)['items'],reason='Review the exact two original submissions.'))
            else:raw=dict(business_decision=answer(evidence,'ask_user')|dict(user_request=request))
        elif purpose=='data':raw=dict(tool_request=dict(op='catalogue_discover'))
        elif purpose=='tool_data':
            from app.research_lab.planning import seal
            receipt=json.loads(messages[-1]['content'])
            assert receipt['local_tool_receipt_ref']==receipt['source_ref']
            assert 'local_tool_receipt' not in receipt
            assert seal(json.loads(packet['materials'][receipt['source_ref']]))==receipt['result_hash']
            raw=sample_reply('data','_question',e.p['original_text'])
        else:raw=sample_reply(purpose,'_question',e.p['original_text'])
        return dict(content=json.dumps(raw),finish_reason='stop',usage=None)
    monkeypatch.setattr(transport.model_channel,'send_once',sender)
    async def wait(action):
        until=monotonic()+45
        while monotonic()<until:
            jobs=worker.jobs(e.ws.root,project)
            if jobs:
                job,=jobs
                if job.state=='completed' and (job.decision or {}).get('action')==action:return job
                assert job.state not in ('needs_reconciliation','blocked'),(job.model_dump(),calls)
            await asyncio.sleep(.025)
        raise AssertionError((jobs,calls))
    async def run():
        app=create_app();base=f'/api/v2/research-lab/projects/{project}/team-review'
        async with app.router.lifespan_context(app),httpx.AsyncClient(transport=httpx.ASGITransport(app=app),base_url='http://127.0.0.1') as client:
            version=(await client.get(base)).json()['review_version']
            assert (await client.post(base+'/jobs',json=dict(review_version=version,allow_role_projection=True))).status_code==202
            first=await wait('ask_user');path=worker.review.context(e.ws.root,project)[3]
            with specialist_rounds.read_snapshot(path) as db:
                original,=rounds.rounds(db,version,project).values();original=deepcopy(original)
            install(e.ws.root)
            final=await wait('round_stopped')
            assert final.job_id==first.job_id
            assert calls.count(('data',None))==calls.count(('tool_data',None))==1
            with specialist_rounds.read_snapshot(path) as db:
                first_round,second=rounds.rounds(db,version,project).values()
                assert first_round==original
                assert second['previous_round']==first_round['round_id'] and len(second['task_ids'])==1
                assert second['ready_binding'] and second['review']['phase']=='applied'
                connection=second['review_connection']
                assert connection['round_review_application']['owner_work_id']!=connection['grouped_review_application']['owner_work_id']
                assert connection['grouped_review_application']['application']['kind']=='review_work'
                assert connection['summary_ancestry']==[first.decision['summary_receipt']]
            with e.ws.connection(readonly=True) as db:
                for table in ('flow_v2_approvals','flow_v2_starts'):
                    assert db.execute('SELECT count(*) FROM '+table).fetchone()[0]==0
            (e.ws.root.parent/'split-review-worker-proof.json').write_text(json.dumps(dict(
                first=first.model_dump(),final=final.model_dump(),connection=connection,calls=calls),indent=2),encoding='utf8')
    asyncio.run(run())
