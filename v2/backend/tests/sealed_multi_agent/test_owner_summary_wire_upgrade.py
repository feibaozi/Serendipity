"""The normal service replaces an unsigned-for-send old claim, never paid wire."""
import asyncio,getpass,json,traceback
from copy import deepcopy
from time import monotonic
import httpx
import pytest
from app.api import research_role_transport as transport,research_team_worker as worker
from app.main import create_app
from app.research_lab import team_owner_work as owner,specialist_rounds
from app.research_lab.chain_budget import ResearchChain,TEAM_OBSERVATION_LIMITS
from app.research_lab.planning import seal
from app.research_lab.model_access import ModelAccess
from test_research_lab_dialogue_u2 import env,ROUTE,quote,grant,invoke
from test_team_dispatch import sample_reply
from test_team_dispatch_summary import answer


@pytest.mark.parametrize('old_stage',['summary','lead'])
def test_normal_service_upgrades_only_unreserved_old_summary_claim(env,monkeypatch,old_stage):
    e=env;project=e.client.post('/projects',json={'original_text':e.p['original_text']}).json()['project_id']
    assert invoke(e,project,grant(e,project,quote(e,project))).status_code==200
    alignment=e.client.get('/projects/'+project+'/intent-alignment').json()
    assert e.client.post('/projects/'+project+'/intent-confirmations',json=dict(expected_epoch=0,
        **alignment['proposal'],minimum_delivery='A supported limitation.',confirm_intent=True)).status_code==200
    ResearchChain(e.ws).create(project,TEAM_OBSERVATION_LIMITS,confirmed_by=getpass.getuser(),ttl_seconds=600,
        mode='live',team_authorization='a'*64,role_design=True)
    monkeypatch.setattr(transport.model_channel,'configured_route',lambda:deepcopy(ROUTE))
    monkeypatch.setattr(worker,'configured_route',lambda:deepcopy(ROUTE))
    append=owner._append;original=[];calls=[]
    pre_send=ModelAccess._before_send
    def traced(self,grant):
        try:return pre_send(self,grant)
        except Exception:
            (e.ws.root.parent/'pre-send-exception.txt').write_text(traceback.format_exc(),encoding='utf8')
            raise
    monkeypatch.setattr(ModelAccess,'_before_send',traced)
    def old_signer(db,version,work_id,event):
        if event['op']=='claim' and event['packet']['stage_origin']['stage']==old_stage and not original:
            # Emulate the previous signer before the very first durable write.
            packet=event['packet'];packet.pop('owner_summary_wire_protocol' if old_stage=='summary' else 'owner_assistance_wire_protocol')
            packet['binding']=seal({key:value for key,value in packet.items() if key!='binding'})
            event['ticket']=owner.ticket(packet);original.append(deepcopy(packet))
        return append(db,version,work_id,event)
    monkeypatch.setattr(owner,'_append',old_signer)
    def sender(route,messages,output,*,before_send,build_messages,native_request=False):
        before_send();assert not native_request
        purpose=build_messages.__self__.purpose.split(':')[1];packet=json.loads(messages[1]['content'])
        stage=packet['stage_origin']['stage'] if purpose=='owner_work' else None
        calls.append((purpose,stage))
        if stage=='lead':raw=dict(business_decision=dict(initial_answer='Check scope.',minimum_delivery=packet['current_business_request']['minimum_delivery'],
            assignments=[dict(task_ref=role,role=role,goal='Report scope.',completion_criteria='Keep limits.',
                refs=sorted(packet['material_directory']),depends_on=[],method_delivery=None) for role in ('display','challenge')]))
        elif stage=='summary':
            assert packet['owner_summary_wire_protocol']==owner.OWNER_SUMMARY_WIRE_PROTOCOL
            assert all('reply' not in item for item in packet['current_business_request']['evidence']['items'])
            raw=dict(business_decision=answer(packet['current_business_request']['evidence'],'stop_round'))
        else:raw=sample_reply(purpose,'_question',e.p['original_text'])
        return dict(content=json.dumps(raw),finish_reason='stop',usage=None)
    monkeypatch.setattr(transport.model_channel,'send_once',sender)
    async def run():
        app=create_app();base=f'/api/v2/research-lab/projects/{project}/team-review'
        async with app.router.lifespan_context(app),httpx.AsyncClient(transport=httpx.ASGITransport(app=app),base_url='http://127.0.0.1') as client:
            version=(await client.get(base)).json()['review_version']
            assert (await client.post(base+'/jobs',json=dict(review_version=version,allow_role_projection=True))).status_code==202
            deadline=monotonic()+35
            while monotonic()<deadline:
                job,=worker.jobs(e.ws.root,project)
                if job.state=='completed':break
                if job.state=='needs_reconciliation' and not original:
                    raise AssertionError((job.model_dump(),(e.ws.root.parent/'pre-send-exception.txt').read_text(encoding='utf8')))
                await asyncio.sleep(.025)
            assert job.state=='completed',job.model_dump()
            source,=original;path=worker.review.context(e.ws.root,project)[3]
            with specialist_rounds.read_snapshot(path) as db:
                state=owner.replay(db,version,source['owner_work_id'])
                assert state['steps'][0]['packet']==source and state['steps'][0]['status']=='contract_superseded'
                field='owner_summary_wire_protocol' if old_stage=='summary' else 'owner_assistance_wire_protocol'
                protocol=owner.OWNER_SUMMARY_WIRE_PROTOCOL if old_stage=='summary' else owner.OWNER_ASSISTANCE_WIRE_PROTOCOL
                assert state['steps'][-1]['packet'][field]==protocol
                assert len(state['steps'])==2 and len([row for row in owner.history(db,version,source['owner_work_id'])
                    if row['event']['op']=='contract_superseded'])==1
            with e.ws.connection(readonly=True) as db:
                assert not db.execute('SELECT 1 FROM model_receipts WHERE request_key=?',(owner.ticket(source),)).fetchone()
                assert not db.execute('SELECT 1 FROM chain_model_links WHERE request_key=?',(owner.ticket(source),)).fetchone()
            assert calls.count(('owner_work','summary'))==1
    asyncio.run(run())
