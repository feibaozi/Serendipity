"""Fixed supplier, real synthetic source; normal HTTP jobs and resident lifespan."""
import asyncio,getpass,json
from copy import deepcopy
from time import monotonic
import httpx
from app.api import research_role_transport as transport,research_team_tools as tools,research_team_worker as worker
from app.main import create_app
from app.research_lab import library_qualification as q,specialist_rounds,library_batch
from app.research_lab.chain_budget import ResearchChain,TEAM_OBSERVATION_LIMITS
from test_library_qualification import library,metadata,env
from test_research_lab_dialogue_u2 import ROUTE,quote,grant,invoke
from test_team_dispatch import sample_reply
from test_team_dispatch_summary import answer


def test_two_parts_finish_after_http_client_leaves(library,monkeypatch):
    e,source,path,intent,_=library
    q.admit(e.ws.root,source,authority_ref='fixture:batch-resident')
    spec=dict(op='library_batch',source={k:v for k,v in intent.items() if k in ('candidate_id','symbol_field','date_field','fields')},
        parts=[dict(label='fixed-'+str(i),symbols=['X'],start=day,end=day) for i,day in enumerate(['2026-02-01','2026-02-02'])],
        adoption=dict(min_rows=1,max_duplicate_keys=0,max_nulls={'value':0},reason='Use the explicit bounded synthetic snapshots.'),
        on_empty='skip',on_partial='pause',on_condition='skip',on_error='continue')
    project=e.client.post('/projects',json={'original_text':e.p['original_text']}).json()['project_id']
    assert invoke(e,project,grant(e,project,quote(e,project))).status_code==200
    aligned=e.client.get('/projects/'+project+'/intent-alignment').json()
    assert e.client.post('/projects/'+project+'/intent-confirmations',json=dict(expected_epoch=0,**aligned['proposal'],minimum_delivery='Qualify two explicit synthetic parts.',confirm_intent=True)).status_code==200
    ResearchChain(e.ws).create(project,TEAM_OBSERVATION_LIMITS,confirmed_by=getpass.getuser(),ttl_seconds=600,mode='live',team_authorization='a'*64,role_design=True)
    monkeypatch.setattr(transport.model_channel,'configured_route',lambda:deepcopy(ROUTE))
    monkeypatch.setattr(worker,'configured_route',lambda:deepcopy(ROUTE))
    calls=[];received=[];scans=[]
    original=q._scan_file
    def scan(*a,**kw):scans.append(1);return original(*a,**kw)
    monkeypatch.setattr(q,'_scan_file',scan)
    role=transport._Provider.role
    def wait_for_first_qualification(self,name,packet):
        if name=='display' and not scans:
            raise worker.review.RoleReceiptPending('Fixed independent role not ready before first qualification')
        return role(self,name,packet)
    monkeypatch.setattr(transport._Provider,'role',wait_for_first_qualification)
    def sender(route,messages,output,*,before_send,build_messages,native_request=False):
        before_send();assert not native_request
        purpose=build_messages.__self__.purpose.split(':')[1];calls.append(purpose)
        body=json.loads(messages[1]['content'])
        if purpose=='owner_work':
            if body['stage_origin']['stage']=='lead':
                raw=dict(business_decision=dict(initial_answer='Check explicit synthetic parts.',minimum_delivery=body['current_business_request']['minimum_delivery'],assignments=[dict(task_ref='batch',role='data',goal='Execute the explicit synthetic batch.',completion_criteria='Return actual local stage facts and limitations.',refs=sorted(body['material_directory']),depends_on=[],method_delivery=None),dict(task_ref='independent',role='display',goal='State delivery limits independently.',completion_criteria='Return a layout limitation.',refs=sorted(body['material_directory']),depends_on=[],method_delivery=None)]))
            else:raw=dict(business_decision=answer(body['current_business_request']['evidence'],'stop_round'))
        elif purpose=='display':
            assert len(scans)==1 # released after first qualification, before second-part decode
            raw=sample_reply('display','_question',e.p['original_text'])
        elif purpose=='data':raw=dict(tool_request=spec)
        elif purpose=='tool_data':
            assert len(scans)==2
            received.append(json.loads(messages[-1]['content']))
            raw=sample_reply('data','_question',e.p['original_text'])
        else:raise AssertionError(purpose)
        return dict(content=json.dumps(raw),finish_reason='stop',usage=None)
    monkeypatch.setattr(transport.model_channel,'send_once',sender)
    original_advance=worker._advance
    turns=[]
    def advance(*a,**kw):
        turns.append(len(scans))
        if scans and not getattr(advance,'checked',False):
            advance.checked=True
            assert len(scans)==1,'batch must yield the same job coordinator between parts'
        return original_advance(*a,**kw)
    monkeypatch.setattr(worker,'_advance',advance)
    async def run():
        app=create_app();base=f'/api/v2/research-lab/projects/{project}/team-review'
        # Submit once, close the request client before starting resident execution.
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app),base_url='http://127.0.0.1') as client:
            version=(await client.get(base)).json()['review_version']
            response=await client.post(base+'/jobs',json=dict(review_version=version,allow_role_projection=True))
            assert response.status_code==202,response.text
        async with app.router.lifespan_context(app):
            deadline=monotonic()+35
            while monotonic()<deadline:
                jobs=worker.jobs(e.ws.root,project)
                if jobs and jobs[0].state=='completed':break
                await asyncio.sleep(.025)
            else:raise AssertionError((jobs,calls,scans))
        assert len(scans)==2 and calls.count('data')==1 and calls.count('tool_data')==1,(calls,scans)
        path=worker.review.context(e.ws.root,project)[3]
        with specialist_rounds.read_snapshot(path) as db:
            batch_id,=db.execute('SELECT batch_id FROM library_batches').fetchone()
            result=library_batch.summary(db,batch_id)
            assert result['counts']==dict(qualified=2,registered=2,inspected=2,adopted=2),result
            events=[(i,json.loads(body)['event']) for i,body in db.execute('SELECT rowid,body FROM specialist_rounds ORDER BY rowid')]
            qualified=next(i for i,event in events if event.get('op')=='stage_result' and event.get('ordinal')==0 and event['result'].get('operation')=='library_qualify')
            independent=next(i for i,event in events if event.get('op')=='collect' and event.get('role')=='display')
            completed=max(i for i,event in events if event.get('op')=='stage_applied' and event['current']['state']=='completed')
            assert qualified<independent<completed,(qualified,independent,completed)
            (e.ws.root.parent/'batch-order-proof.json').write_text(json.dumps(dict(first_qualification_result_row=qualified,independent_display_collect_row=independent,batch_terminal_row=completed)),encoding='utf-8')
        wire=json.dumps(received)
        assert '777.25' not in wire and '999.75' not in wire and 'DO_NOT_EXPORT' not in wire
    asyncio.run(run())
