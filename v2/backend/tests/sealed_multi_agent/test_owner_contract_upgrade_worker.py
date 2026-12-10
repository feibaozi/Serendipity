"""Historical-contract release emulation through normal fixed-provider service.

The fixture emulates the old declared output capability while creating original
claims/real local ModelAccess receipts; it never edits those records afterwards.
Activating the current declaration models deploying the reviewed capability.
"""
import asyncio,getpass,json,sqlite3,traceback
from threading import Event
from copy import deepcopy
from time import monotonic
import httpx,pytest
from app.api import research_role_transport as transport,research_team_worker as worker
from app.main import create_app
from app.research_lab import specialist_rounds,team_owner_work as owner,team_dispatch_summary as summary,team_summary_work as adapter
from app.research_lab.chain_budget import ResearchChain,TEAM_OBSERVATION_LIMITS
from test_research_lab_dialogue_u2 import env,ROUTE,quote,grant,invoke
from test_team_dispatch import sample_reply
from test_team_dispatch_summary import answer


@pytest.mark.parametrize('origin',['unreserved','no_progress','paused'])
def test_original_owner_receives_actual_contract_upgrade_once(env,monkeypatch,origin):
    e=env
    project=e.client.post('/projects',json={'original_text':e.p['original_text']}).json()['project_id']
    assert invoke(e,project,grant(e,project,quote(e,project))).status_code==200
    alignment=e.client.get('/projects/'+project+'/intent-alignment').json()
    assert e.client.post('/projects/'+project+'/intent-confirmations',json=dict(expected_epoch=0,
        **alignment['proposal'],minimum_delivery='Report the scope boundary.',confirm_intent=True)).status_code==200
    ResearchChain(e.ws).create(project,TEAM_OBSERVATION_LIMITS,confirmed_by=getpass.getuser(),
        ttl_seconds=900,mode='live',team_authorization='a'*64,role_design=True)
    monkeypatch.setattr(transport.model_channel,'configured_route',lambda:deepcopy(ROUTE))
    monkeypatch.setattr(worker,'configured_route',lambda:deepcopy(ROUTE))
    current_protocol=summary.USER_REQUEST_PROTOCOL;current_schema=summary.output_schema
    enabled=False;activated=[];calls=[];old_packets=[];new_packets=[];protected=[]
    def legacy_schema(evidence):
        schema=current_schema(evidence)
        if not enabled:
            schema['properties'].pop('user_request',None);schema['$defs'].pop('UserRequest',None)
        return schema
    monkeypatch.setattr(summary,'USER_REQUEST_PROTOCOL',None)
    monkeypatch.setattr(summary,'output_schema',legacy_schema)
    def activate(packet,state):
        nonlocal enabled
        if enabled:return
        activated.append(dict(state=state,packet=deepcopy(packet)))
        enabled=True;monkeypatch.setattr(summary,'USER_REQUEST_PROTOCOL',current_protocol)
    receive=worker.review._receive_owner_work
    def receive_observed(db,root,actual_project,version,packet,raw,**kwargs):
        value=receive(db,root,actual_project,version,packet,raw,**kwargs)
        if packet['stage_origin']['stage']=='summary':
            state=owner.replay(db,version,packet['owner_work_id'])
            if not enabled and state['state']==origin:
                activate(packet,state['state'])
        return value
    monkeypatch.setattr(worker.review,'_receive_owner_work',receive_observed)
    original_owner_call=transport._Provider.owner_work
    def owner_call(provider,packet,ticket):
        if (origin=='unreserved' and not enabled and packet['stage_origin']['stage']=='summary'):
            activate(packet,'unreserved')
            # The current writer now refuses this old declaration before authorize.
        try:return original_owner_call(provider,packet,ticket)
        except BaseException:
            with (e.ws.root.parent/'upgrade-error.txt').open('a',encoding='utf8') as out:out.write(traceback.format_exc()+'\n')
            raise
    monkeypatch.setattr(transport._Provider,'owner_work',owner_call)
    def pause(packet):
        context=packet['stall_context']
        return dict(stall_disposition=dict(action='pause',reason='Retain the evidence boundary after reviewing the available capabilities.',
            known=[dict(text='Only the currently recorded evidence is established.',refs=['_question'])],
            gaps=['No additional research observations have been established.'],
            attempted_steps=[item['step_binding'] for item in context['known_steps']],
            reopen_when='A genuinely different capability or material fact becomes available.',wait_for=None,user_need=None))
    def sender(route,messages,output,*,before_send,build_messages,native_request=False):
        before_send();assert not native_request
        purpose=build_messages.__self__.purpose.split(':')[1]
        packet=json.loads(messages[1]['content']);calls.append(purpose)
        stage=packet['stage_origin']['stage'] if purpose=='owner_work' else None
        if stage=='lead':
            raw=dict(business_decision=dict(initial_answer='Document the current evidence boundary.',
                minimum_delivery=packet['current_business_request']['minimum_delivery'],assignments=[dict(
                    task_ref=role,role=role,goal='Report supported scope.',completion_criteria='Preserve limitations.',
                    refs=sorted(packet['material_directory']),depends_on=[],method_delivery=None) for role in ('display','challenge')]))
        elif stage=='summary':
            if not enabled:
                old_packets.append(deepcopy(packet))
                if packet.get('stall_context') is not None:raw=pause(packet)
                else:raw=dict(business_decision=answer(packet['current_business_request']['evidence'],'ask_user'))
            else:
                new_packets.append(deepcopy(packet))
                if origin=='paused':
                    assert packet['stall_context']['prior_disposition_opinion']['action']=='pause'
                    raw=pause(packet)
                else:
                    if origin=='no_progress':
                        assert packet['work_resume_context']['works']==[]
                        assert any(item['kind']=='owner_contract_capability' for item in packet['work_resume_context']['purpose']['decision_uses'])
                    raw=dict(business_decision=answer(packet['current_business_request']['evidence'],'stop_round'))
        else:raw=sample_reply(purpose,'_question',e.p['original_text'])
        return dict(content=json.dumps(raw),finish_reason='stop',usage=None)
    monkeypatch.setattr(transport.model_channel,'send_once',sender)
    base=f'/api/v2/research-lab/projects/{project}/team-review'
    async def run():
        app=create_app();deadline=monotonic()+(120 if origin=='paused' else 40)
        async with app.router.lifespan_context(app),httpx.AsyncClient(transport=httpx.ASGITransport(app=app),base_url='http://127.0.0.1') as client:
            version=(await client.get(base)).json()['review_version']
            assert (await client.post(base+'/jobs',json=dict(review_version=version,allow_role_projection=True))).status_code==202
            while monotonic()<deadline:
                panel=(await client.get(base)).json()
                found=[item for item in panel['owner_works'] if item['stage_origin']['stage']=='summary']
                job,=worker.jobs(e.ws.root,project)
                if new_packets and found and (found[0]['state']=='paused' if origin=='paused' else job.state=='completed'):
                    break
                await asyncio.sleep(.025)
            else:raise AssertionError(dict(job=job.model_dump(),panel=panel,calls=calls,enabled=enabled))
            assert len(activated)==1 and len(new_packets)==1
            source=activated[0]['packet'];owner_id=source['owner_work_id'];journal=worker.review.context(e.ws.root,project)[3]
            with specialist_rounds.read_snapshot(journal) as db:
                state=owner.replay(db,version,owner_id)
                assert state['steps'][-1]['packet']['owner_work_id']==owner_id
                original=next(step for step in state['steps'] if step['packet']['binding']==source['binding'])
                assert original['packet']==source
                if origin=='unreserved':
                    assert original['status']=='contract_superseded'
                    assert len([r for r in owner.history(db,version,owner_id) if r['event']['op']=='contract_superseded'])==1
                else:
                    assert original['status']=='accepted' if origin=='paused' else original['status']=='no_progress'
                    assert owner.require_known_result(db,version,owner_id,source['binding'])['packet']==source
                assert state['steps'][-1]['packet']['contract_update']['protocol']==current_protocol
                assert {t['role'] for t in worker.review.team_dispatch.status(db,version)['tasks'].values()}=={'display','challenge'}
                current=deepcopy(owner.history(db,version,owner_id))
                if origin=='paused':
                    assert state['steps'][-1]['packet']['stall_context']['basis']['capabilities']
                    assert owner._stall().candidate(db,version,state) is None
            with e.ws.connection(readonly=True) as db:
                ledger={t:db.execute('SELECT * FROM '+t+' ORDER BY rowid').fetchall() for t in ('model_receipts','model_grants','chain_model_links')}
                if origin=='unreserved':assert not db.execute('SELECT 1 FROM model_receipts WHERE request_key=?',(owner.ticket(source),)).fetchone()
                else:
                    assert db.execute('SELECT 1 FROM model_receipts WHERE request_key=?',(owner.ticket(source),)).fetchone()
            # Already transported originals must not be replaced; final/new claim
            # is also not a schema-change candidate. No source or ledger mutation.
            assert not owner.refresh_unreserved_contract(e.ws.root,project,version,owner_id)
            with e.ws.connection(readonly=True) as db:
                assert ledger=={t:db.execute('SELECT * FROM '+t+' ORDER BY rowid').fetchall() for t in ledger}
                assert db.execute('SELECT count(*) FROM flow_v2_approvals').fetchone()[0]==0
                assert db.execute('SELECT count(*) FROM flow_v2_starts').fetchone()[0]==0
            with specialist_rounds.read_snapshot(journal) as db:assert current==owner.history(db,version,owner_id)
            count=len(calls);await asyncio.sleep(.2)
            assert len(calls)==count
            (e.ws.root.parent/'contract-upgrade-proof.json').write_text(json.dumps(dict(origin=origin,
                calls=calls,activated=activated,owner_work_id=owner_id,job=job.model_dump(),new_packet=new_packets[0]),indent=2),encoding='utf8')
    asyncio.run(run())


@pytest.mark.parametrize('receipt_state',['returned','unknown'])
def test_paid_or_unknown_original_claim_is_never_contract_replaced(env,monkeypatch,receipt_state):
    e=env
    project=e.client.post('/projects',json={'original_text':e.p['original_text']}).json()['project_id']
    assert invoke(e,project,grant(e,project,quote(e,project))).status_code==200
    alignment=e.client.get('/projects/'+project+'/intent-alignment').json()
    assert e.client.post('/projects/'+project+'/intent-confirmations',json=dict(expected_epoch=0,
        **alignment['proposal'],minimum_delivery='A supported scope boundary.',confirm_intent=True)).status_code==200
    ResearchChain(e.ws).create(project,TEAM_OBSERVATION_LIMITS,confirmed_by=getpass.getuser(),
        ttl_seconds=600,mode='live',team_authorization='a'*64,role_design=True)
    monkeypatch.setattr(transport.model_channel,'configured_route',lambda:deepcopy(ROUTE))
    monkeypatch.setattr(worker,'configured_route',lambda:deepcopy(ROUTE))
    current_protocol=summary.USER_REQUEST_PROTOCOL;schema=summary.output_schema
    enabled=False;entered,release=Event(),Event();original=[];calls=[]
    def declared(evidence):
        value=schema(evidence)
        if not enabled:value['properties'].pop('user_request',None);value['$defs'].pop('UserRequest',None)
        return value
    monkeypatch.setattr(summary,'USER_REQUEST_PROTOCOL',None)
    monkeypatch.setattr(summary,'output_schema',declared)
    receive=worker.review._receive_owner_work
    def held_receive(db,root,p,version,packet,raw,**kwargs):
        if packet['stage_origin']['stage']=='summary' and not enabled:
            original.append(deepcopy(packet));entered.set();assert release.wait(12)
        return receive(db,root,p,version,packet,raw,**kwargs)
    monkeypatch.setattr(worker.review,'_receive_owner_work',held_receive)
    actual_call=transport._Provider.owner_work
    def held_unknown(provider,packet,ticket):
        try:return actual_call(provider,packet,ticket)
        except Exception:
            if receipt_state=='unknown' and packet['stage_origin']['stage']=='summary' and not enabled:
                original.append(deepcopy(packet));entered.set();assert release.wait(12)
            raise
    monkeypatch.setattr(transport._Provider,'owner_work',held_unknown)
    def sender(route,messages,output,*,before_send,build_messages,native_request=False):
        before_send();calls.append(build_messages.__self__.purpose.split(':')[1])
        purpose=calls[-1];packet=json.loads(messages[1]['content'])
        if purpose=='owner_work' and packet['stage_origin']['stage']=='lead':
            raw=dict(business_decision=dict(initial_answer='Document limitations.',
                minimum_delivery=packet['current_business_request']['minimum_delivery'],assignments=[dict(
                    task_ref=role,role=role,goal='Report scope.',completion_criteria='Return limitations.',
                    refs=sorted(packet['material_directory']),depends_on=[],method_delivery=None) for role in ('display','challenge')]))
        elif purpose=='owner_work':
            if receipt_state=='unknown' and not enabled:raise TimeoutError('Fixed transport uncertainty fixture')
            raw=dict(business_decision=answer(packet['current_business_request']['evidence'],'stop_round' if enabled else 'ask_user'))
        else:raw=sample_reply(purpose,'_question',e.p['original_text'])
        return dict(content=json.dumps(raw),finish_reason='stop',usage=None)
    monkeypatch.setattr(transport.model_channel,'send_once',sender)
    def ledger():
        with e.ws.connection(readonly=True) as db:
            return {t:db.execute('SELECT * FROM '+t+' ORDER BY rowid').fetchall() for t in ('model_grants','model_receipts','chain_model_links')}
    async def run():
        nonlocal enabled
        app=create_app()
        try:
            async with app.router.lifespan_context(app),httpx.AsyncClient(transport=httpx.ASGITransport(app=app),base_url='http://127.0.0.1') as client:
                base=f'/api/v2/research-lab/projects/{project}/team-review'
                version=(await client.get(base)).json()['review_version']
                assert (await client.post(base+'/jobs',json=dict(review_version=version,allow_role_projection=True))).status_code==202
                deadline=monotonic()+25
                while not entered.is_set() and monotonic()<deadline:await asyncio.sleep(.025)
                assert entered.is_set(),calls
                packet,=original;ticket=owner.ticket(packet);path=worker.review.context(e.ws.root,project)[3]
                with e.ws.connection(readonly=True) as db:
                    actual=json.loads(db.execute('SELECT result FROM model_receipts WHERE request_key=?',(ticket,)).fetchone()[0])
                    assert actual['status']==receipt_state
                before=ledger()
                with specialist_rounds.read_snapshot(path) as db:history=deepcopy(owner.history(db,version,packet['owner_work_id']))
                enabled=True;monkeypatch.setattr(summary,'USER_REQUEST_PROTOCOL',current_protocol)
                count=len(calls)
                assert not await asyncio.to_thread(owner.refresh_unreserved_contract,e.ws.root,project,version,packet['owner_work_id'])
                assert before==ledger() and len(calls)==count
                with specialist_rounds.read_snapshot(path) as db:
                    assert history==owner.history(db,version,packet['owner_work_id'])
                    assert owner.replay(db,version,packet['owner_work_id'])['claim']==packet
                (e.ws.root.parent/'protected-original-proof.json').write_text(json.dumps(dict(
                    status=receipt_state,ticket=ticket,calls_before_release=count,
                    original_claim_unchanged=True,ledger_rows_unchanged=True,original_transports=1),indent=2),encoding='utf8')
                release.set()
        finally:release.set()
    asyncio.run(run())
