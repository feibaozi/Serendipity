"""A dead original producer's exact reserved ticket is preserved and retired locally."""
import asyncio,getpass,json,socket,subprocess,sys,os
from pathlib import Path
from copy import deepcopy
from time import monotonic
import httpx,pytest
from app.api import research_role_transport as transport,research_team_worker as worker
from app.main import create_app
from app.research_lab import team_owner_work as owner,specialist_rounds,owner_contract_reconciliation as settlement
from app.research_lab.chain_budget import ResearchChain,TEAM_OBSERVATION_LIMITS
from app.research_lab.planning import seal
from test_research_lab_dialogue_u2 import env,ROUTE,quote,grant,invoke
from test_team_dispatch import sample_reply
from test_team_dispatch_summary import answer

CHILD='''import getpass,json,os,socket,sys
from pathlib import Path
sys.path.insert(0,sys.argv[1])
from app.api import research_role_transport as transport,research_lab as api
value=json.loads(Path(sys.argv[2]).read_text(encoding="utf8"))
getpass.getuser=lambda:value['owner']
socket.socket.connect=lambda *a,**k:(_ for _ in ()).throw(AssertionError('no network'))
api.configured_route=lambda:value['route']
transport.model_channel.configured_route=lambda:value['route']
guard=transport._Provider._require_current_writer
def historical(self,slot,packet):
 p=dict(packet)
 if slot=='owner_work' and p['stage_origin']['stage']=='summary':p['owner_summary_wire_protocol']='owner_summary_opinions_v1'
 return guard(self,slot,p)
transport._Provider._require_current_writer=historical
def crash(*a,**kw):
 if value['phase']=='transport_authorized':kw['before_send']()
 Path(sys.argv[3]).write_text(json.dumps({'pid':os.getpid(),'stage':'protocol_send_before_callback'}))
 os._exit(19)
transport.model_channel.send_once=crash
provider=transport._Provider(Path(value['root']),value['project'],value['version'],value['chain'],value['owner'],value['route'],True)
provider.owner_work(value['packet'],value['ticket'])
raise AssertionError('producer did not crash at reservation boundary')
'''


@pytest.mark.parametrize('phase',['reserved','transport_authorized'])
def test_reserved_original_is_settled_after_producer_exit_then_same_job_resumes(env,monkeypatch,phase):
    e=env;project=e.client.post('/projects',json={'original_text':e.p['original_text']}).json()['project_id']
    assert invoke(e,project,grant(e,project,quote(e,project))).status_code==200
    alignment=e.client.get('/projects/'+project+'/intent-alignment').json()
    assert e.client.post('/projects/'+project+'/intent-confirmations',json=dict(expected_epoch=0,
        **alignment['proposal'],minimum_delivery='A supported scope limitation.',confirm_intent=True)).status_code==200
    chain=ResearchChain(e.ws).create(project,TEAM_OBSERVATION_LIMITS,confirmed_by=getpass.getuser(),ttl_seconds=600,
        mode='live',team_authorization='a'*64,role_design=True)
    monkeypatch.setattr(transport.model_channel,'configured_route',lambda:deepcopy(ROUTE))
    monkeypatch.setattr(worker,'configured_route',lambda:deepcopy(ROUTE))
    original=[];calls=[];children=[];append=owner._append;actual=transport._Provider.owner_work
    def signer(db,version,work,event):
        if event['op']=='claim' and event['packet']['stage_origin']['stage']=='summary' and not original:
            packet=event['packet'];packet.pop('owner_summary_wire_protocol')
            packet['binding']=seal({k:v for k,v in packet.items() if k!='binding'})
            event['ticket']=owner.ticket(packet);original.append(deepcopy(packet))
        return append(db,version,work,event)
    monkeypatch.setattr(owner,'_append',signer)
    def child_owner(provider,packet,ticket):
        if packet['stage_origin']['stage']=='summary' and 'owner_summary_wire_protocol' not in packet:
            directory=e.ws.root.parent
            script=directory/'reserved-producer.py';script.write_text(CHILD,encoding='utf8')
            payload=directory/'reserved-producer-input.json';payload.write_text(json.dumps(dict(root=str(e.ws.root),
                project=project,version=provider.version,chain=chain,owner=getpass.getuser(),route=ROUTE,packet=packet,ticket=ticket,phase=phase)),encoding='utf8')
            marker=directory/'reserved-producer-exit.json'
            process=subprocess.Popen([sys.executable,str(script),str(Path(transport.__file__).resolve().parents[2]),str(payload),str(marker)],
                stdout=subprocess.PIPE,stderr=subprocess.PIPE,creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
            try:out,error=process.communicate(timeout=20)
            except subprocess.TimeoutExpired:
                process.kill();process.communicate();raise
            assert process.returncode==19,(process.returncode,error.decode(errors='replace'))
            children.append(json.loads(marker.read_text()))
            raise worker.review.RoleReceiptPending('original abandoned reservation remains frozen')
        return actual(provider,packet,ticket)
    monkeypatch.setattr(transport._Provider,'owner_work',child_owner)
    def sender(route,messages,output,*,before_send,build_messages,native_request=False):
        before_send();assert not native_request
        purpose=build_messages.__self__.purpose.split(':')[1];packet=json.loads(messages[1]['content'])
        stage=packet['stage_origin']['stage'] if purpose=='owner_work' else None;calls.append((purpose,stage))
        if stage=='lead':raw=dict(business_decision=dict(initial_answer='Check scope.',minimum_delivery=packet['current_business_request']['minimum_delivery'],
            assignments=[dict(task_ref=role,role=role,goal='Report scope.',completion_criteria='Keep limits.',
                refs=sorted(packet['material_directory']),depends_on=[],method_delivery=None) for role in ('display','challenge')]))
        elif stage=='summary':raw=dict(business_decision=answer(packet['current_business_request']['evidence'],'stop_round'))
        else:raw=sample_reply(purpose,'_question',e.p['original_text'])
        return dict(content=json.dumps(raw),finish_reason='stop',usage=None)
    monkeypatch.setattr(transport.model_channel,'send_once',sender)
    async def wait_for(predicate):
        until=monotonic()+35
        while monotonic()<until:
            jobs=worker.jobs(e.ws.root,project)
            if jobs and predicate(jobs[0]):return jobs[0]
            await asyncio.sleep(.025)
        raise AssertionError(jobs)
    async def run():
        base=f'/api/v2/research-lab/projects/{project}/team-review';app=create_app()
        async with app.router.lifespan_context(app),httpx.AsyncClient(transport=httpx.ASGITransport(app=app),base_url='http://127.0.0.1') as client:
            version=(await client.get(base)).json()['review_version']
            assert (await client.post(base+'/jobs',json=dict(review_version=version,allow_role_projection=True))).status_code==202
            first=await wait_for(lambda job:children and job.state in ('waiting','needs_reconciliation','blocked'))
        packet,=original;ticket=owner.ticket(packet);path=worker.review.context(e.ws.root,project)[3]
        def original_rows():
            with e.ws.connection(readonly=True) as db:
                return {name:[tuple(row) for row in db.execute('SELECT * FROM '+name+' ORDER BY rowid')]
                        for name in ('model_grants','model_receipts','chain_model_links')}
        before=original_rows()
        with e.ws.connection(readonly=True) as db:
            result=json.loads(db.execute('SELECT result FROM model_receipts WHERE request_key=?',(ticket,)).fetchone()[0])
            assert result['status']=='unknown' and result['transport_phase']==phase
        assert not owner.refresh_unreserved_contract(e.ws.root,project,version,packet['owner_work_id'])
        with socket.socket() as port_probe:port_probe.bind(('127.0.0.1',0));port=port_probe.getsockname()[1]
        attestation=dict(operator=getpass.getuser(),producer_pid=children[0]['pid'],producer_port=port,
            ownership_proof_hash=seal(children[0]),reason='Fixed original producer exited before its send callback.')
        if phase=='transport_authorized':
            with pytest.raises(ValueError,match='exact reserved'):
                settlement.reconcile_reserved_contract(e.ws.root,project,version,packet['owner_work_id'],attestation=attestation)
            assert original_rows()==before
            with specialist_rounds.read_snapshot(path) as db:
                assert owner.replay(db,version,packet['owner_work_id'])['claim']==packet
            assert calls.count(('owner_work','summary'))==0
            return
        live=dict(attestation,producer_pid=os.getpid())
        with pytest.raises(ValueError,match='present'):
            settlement.reconcile_reserved_contract(e.ws.root,project,version,packet['owner_work_id'],attestation=live)
        lock_name='team-worker-job-'+seal(first.job_id)+'.sqlite'
        with worker._consumer_lock(e.ws.root,lock_name) as acquired:
            assert acquired
            with pytest.raises(ValueError,match='active consumer'):
                settlement.reconcile_reserved_contract(e.ws.root,project,version,packet['owner_work_id'],attestation=attestation)
        binding=settlement.reconcile_reserved_contract(e.ws.root,project,version,packet['owner_work_id'],attestation=attestation)
        assert original_rows()==before
        assert settlement.reconcile_reserved_contract(e.ws.root,project,version,packet['owner_work_id'],attestation=attestation)==binding
        app=create_app()
        async with app.router.lifespan_context(app):
            final=await wait_for(lambda job:job.state=='completed')
            assert final.job_id==first.job_id
        with specialist_rounds.read_snapshot(path) as db:
            state=owner.replay(db,version,packet['owner_work_id'])
            assert state['steps'][0]['packet']==packet and state['steps'][0]['status']=='contract_superseded'
            assert state['steps'][-1]['packet']['owner_summary_wire_protocol']==owner.OWNER_SUMMARY_WIRE_PROTOCOL
        with e.ws.connection(readonly=True) as db:
            assert json.loads(db.execute('SELECT result FROM model_receipts WHERE request_key=?',(ticket,)).fetchone()[0])==result
        assert calls.count(('owner_work','summary'))==1
    asyncio.run(run())
