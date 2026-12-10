"""Installed platform facts reopen a material request without fabricating an answer."""
import asyncio,getpass,json
from copy import deepcopy
from time import monotonic
import httpx
import pytest
from app.api import research_role_transport as transport,research_team_worker as worker
from app.main import create_app
from app.research_lab import specialist_rounds,team_dispatch_summary as summaries,team_user_clarification as intake
from app.research_lab import team_research_rounds,team_platform_capability_reassessment as capability
from app.research_lab.chain_budget import ResearchChain,TEAM_OBSERVATION_LIMITS
from test_research_lab_dialogue_u2 import env,ROUTE,quote,grant,invoke
from test_team_dispatch import sample_reply
from test_library_metadata import metadata
from test_owner_library_context import install


def test_completed_material_request_receives_installed_library_fact_once(env,monkeypatch,metadata):
    e=env
    project=e.client.post('/projects',json={'original_text':e.p['original_text']}).json()['project_id']
    assert invoke(e,project,grant(e,project,quote(e,project))).status_code==200
    alignment=e.client.get('/projects/'+project+'/intent-alignment').json()
    assert e.client.post('/projects/'+project+'/intent-confirmations',json=dict(expected_epoch=0,
        **alignment['proposal'],minimum_delivery='A supported scope decision.',confirm_intent=True)).status_code==200
    chain=ResearchChain(e.ws).create(project,TEAM_OBSERVATION_LIMITS,confirmed_by=getpass.getuser(),
        ttl_seconds=600,mode='live',team_authorization='a'*64,role_design=True)
    monkeypatch.setattr(transport.model_channel,'configured_route',lambda:deepcopy(ROUTE))
    monkeypatch.setattr(worker,'configured_route',lambda:deepcopy(ROUTE))
    calls=[];received=[]
    request=dict(kind='material',question='Which locally available material can support the requested scope?',
        reason='The currently visible registered catalogue does not establish coverage.',refs=['_question'],
        impact='Determine whether the evidence gap can be resolved.',scope='Local research material coverage; no computation or raw transfer')
    def sender(route,messages,output,*,before_send,build_messages,native_request=False):
        before_send();assert not native_request
        purpose=build_messages.__self__.purpose.split(':')[1]
        body=json.loads(messages[1]['content']);stage=body['stage_origin']['stage'] if purpose=='owner_work' else None
        calls.append((purpose,stage))
        if stage=='lead':
            raw=dict(business_decision=dict(initial_answer='Check the evidence boundary.',
                minimum_delivery=body['current_business_request']['minimum_delivery'],assignments=[dict(
                    task_ref=role,role=role,goal='Report supported scope.',completion_criteria='Preserve limitations.',
                    refs=sorted(body['material_directory']),depends_on=[],method_delivery=None) for role in ('display','challenge')]))
        elif stage=='summary':
            evidence=body['current_business_request']['evidence']
            # Fixed reviewer consumes the new approved opinion view, never the
            # old full proposal/rendering retained in the local journal.
            def decision(next_step):
                return dict(items=[dict(task_id=item['task_id'],work_id=item['work_id'],role=item['role'],
                    outcome='adopt',reason='Review the returned limited opinion.',
                    basis=item['opinion']['caveat' if item['role']=='display' else 'reason'])
                    for item in evidence['items']],next_step=next_step,reason='Lead recommendation only.')
            markers=evidence.get('platform_capability_reassessments',[])
            if markers:
                assert len(markers)==1 and markers[0]['authorized_to_execute'] is False
                assert markers[0]['capabilities']['library_research']['purpose_status']=='installed'
                assert not evidence.get('user_clarifications')
                received.append(deepcopy(markers[0]))
                raw=dict(business_decision=decision('stop_round'))
            else:raw=dict(business_decision=decision('ask_user')|dict(user_request=request))
        else:raw=sample_reply(purpose,'_question',e.p['original_text'])
        return dict(content=json.dumps(raw),finish_reason='stop',usage=None)
    monkeypatch.setattr(transport.model_channel,'send_once',sender)
    base=f'/api/v2/research-lab/projects/{project}/team-review'
    async def wait_for(action):
        deadline=monotonic()+35
        while monotonic()<deadline:
            jobs=worker.jobs(e.ws.root,project)
            if jobs:
                job,=jobs
                if job.state=='completed' and (job.decision or {}).get('action')==action:return job
                assert job.state not in ('needs_reconciliation','blocked'),(job.model_dump(),calls)
            await asyncio.sleep(.025)
        raise AssertionError((jobs,calls))
    async def run():
        app=create_app()
        async with app.router.lifespan_context(app),httpx.AsyncClient(transport=httpx.ASGITransport(app=app),base_url='http://127.0.0.1') as client:
            version=(await client.get(base)).json()['review_version']
            assert (await client.post(base+'/jobs',json=dict(review_version=version,allow_role_projection=True))).status_code==202
            first=await wait_for('ask_user');receipt=first.decision['summary_receipt']
            panel=(await client.get(base)).json();original=deepcopy(panel['owner_user_requests'])
            assert original[0]['state']=='pending'
            path=worker.review.context(e.ws.root,project)[3]
            with specialist_rounds.read_snapshot(path) as db:
                original_rounds=team_research_rounds.rounds(db,version,project)
                original_summary=deepcopy(summaries.require_owner_summary(db,version,receipt))
                assert capability.discovery_candidate(db,project,version,receipt) is False
            # A real supported local-purpose install is a platform fact, not a
            # user answer or a model-generated assertion of new permission.
            install(e.ws.root)
            final=await wait_for('round_stopped')
            assert final.job_id==first.job_id and final.chain_id==chain
            assert final.decision['summary_receipt']!=receipt and len(received)==1
            assert not (await client.get(base)).json()['owner_user_requests']
            with specialist_rounds.read_snapshot(path) as db:
                assert intake.bindings(db,project,version)==[]
                assert team_research_rounds.rounds(db,version,project)==original_rounds
                events=[r for r in worker.review.team_dispatch._history(db,version) if r['event']['op']==capability.OP]
                assert len(events)==1
                assert summaries.require_owner_summary(db,version,receipt)==original_summary
                summaries.require_owner_summary(db,version,final.decision['summary_receipt'])
                assert capability.discovery_candidate(db,project,version,final.decision['summary_receipt']) is False
                marker=capability.require_authority(db,e.ws.root,project,version,events[0],current=True)
                original_manifest=capability.work.platform_capabilities
                def unrelated(current_db=None):
                    manifest=original_manifest(current_db)
                    manifest['operation_hashes']['unrelated_tool']='f'*64
                    return manifest
                with monkeypatch.context() as patch:
                    patch.setattr(capability.work,'platform_capabilities',unrelated)
                    assert capability.require_authority(db,e.ws.root,project,version,events[0],current=True)==marker
                with pytest.raises(ValueError,match='another project'):
                    capability.require_authority(db,e.ws.root,'0'*32,version,events[0],current=True)
            assert calls.count(('owner_work','summary'))==2
            assert calls.count(('display',None))==calls.count(('challenge',None))==1
            with e.ws.connection(readonly=True) as db:
                for table in ('flow_v2_approvals','flow_v2_starts'):
                    assert db.execute('SELECT count(*) FROM '+table).fetchone()[0]==0
                assert db.execute('SELECT count(*) FROM flow_sources').fetchone()[0]==1
            (e.ws.root.parent/'completed-library-capability-proof.json').write_text(json.dumps(dict(
                first=first.model_dump(),final=final.model_dump(),original_request=original,received=received,calls=calls),indent=2),encoding='utf8')
    asyncio.run(run())
