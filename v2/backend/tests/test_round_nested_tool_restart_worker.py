"""Resume a paid nested tool_request before its second local tool was accepted."""
import asyncio,getpass,json
from copy import deepcopy
from threading import Event
from time import monotonic
import httpx
import pytest
from app.api import research_role_transport as transport,research_team_worker as worker,research_team_tools as tools
from app.main import create_app
from app.research_lab import specialist_rounds,team_dispatch as dispatch
from app.research_lab.chain_budget import ResearchChain,TEAM_OBSERVATION_LIMITS
from test_research_lab_dialogue_u2 import env,ROUTE,quote,grant,invoke
from test_team_dispatch import sample_reply
from test_team_dispatch_summary import answer
from test_library_metadata import metadata


@pytest.mark.parametrize('reuse_prefix', [False, True])
def test_paid_nested_tool_request_survives_normal_lifecycle_restart_without_replay(env,metadata,monkeypatch,reuse_prefix):
    e=env;project=e.client.post('/projects',json={'original_text':e.p['original_text']}).json()['project_id']
    assert invoke(e,project,grant(e,project,quote(e,project))).status_code==200
    aligned=e.client.get('/projects/'+project+'/intent-alignment').json()
    assert e.client.post('/projects/'+project+'/intent-confirmations',json=dict(expected_epoch=0,
        **aligned['proposal'],minimum_delivery='A supported metadata scope statement.',confirm_intent=True)).status_code==200
    chain=ResearchChain(e.ws).create(project,TEAM_OBSERVATION_LIMITS,confirmed_by=getpass.getuser(),
        ttl_seconds=600,mode='live',team_authorization='a'*64,role_design=True)
    monkeypatch.setattr(transport.model_channel,'configured_route',lambda:deepcopy(ROUTE))
    monkeypatch.setattr(worker,'configured_route',lambda:deepcopy(ROUTE))
    parked,restarted=Event(),Event();calls=[];executions=[];boundary={}
    second=dict(tool_request=dict(op='catalogue_inspect',dataset_id=e.d['dataset_id']))
    third=dict(tool_request=dict(op='library_metadata'))
    if not reuse_prefix:
        monkeypatch.setattr(worker.review,'_resume_paid_tools',lambda path,provider,packet,raw:(0,raw,None))
    repeated=[]
    accept=tools.accept
    def observed_accept(*args,turn):
        if restarted.is_set():
            repeated.append(turn)
        return accept(*args,turn=turn)
    monkeypatch.setattr(tools,'accept',observed_accept)
    def sender(route,messages,output,*,before_send,build_messages,native_request=False):
        before_send();assert not native_request
        purpose=build_messages.__self__.purpose.split(':')[1];body=json.loads(messages[1]['content']);calls.append(purpose)
        if purpose=='owner_work':
            if body['stage_origin']['stage']=='lead':raw=dict(business_decision=dict(initial_answer='Inspect the metadata scope.',
                minimum_delivery=body['current_business_request']['minimum_delivery'],assignments=[dict(task_ref='metadata',role='data',
                    goal='Inspect catalogue metadata.',completion_criteria='Return metadata scope and limitations.',
                    refs=sorted(body['material_directory']),depends_on=[],method_delivery=None)]))
            else:raw=dict(business_decision=answer(body['current_business_request']['evidence'],'stop_round'))
        elif purpose=='data':
            assert calls.count('data')==1
            raw=dict(tool_request=dict(op='catalogue_discover'))
        else:
            assert purpose=='tool_data'
            if calls.count('tool_data')==1:raw=deepcopy(second)
            elif calls.count('tool_data')==2:raw=deepcopy(third)
            else:
                assert calls.count('tool_data')==3 and restarted.is_set()
                assert 'catalogue_inspect' in json.dumps(messages)
                raw=sample_reply('data','_question',e.p['original_text'])
        return dict(content=json.dumps(raw),finish_reason='stop',usage=None)
    monkeypatch.setattr(transport.model_channel,'send_once',sender)
    perform=tools._perform
    def observed_perform(root,scope,role,request,*args,**kwargs):
        executions.append(request['intent']['op'])
        return perform(root,scope,role,request,*args,**kwargs)
    monkeypatch.setattr(tools,'_perform',observed_perform)
    tool_turn=transport._Provider.tool_turn
    def after_paid(provider,role,packet,turn,result):
        raw=tool_turn(provider,role,packet,turn,result)
        if role=='data' and turn==1 and not restarted.is_set():
            assert raw==third
            boundary.update(packet=deepcopy(packet),turn=turn,raw=deepcopy(raw),provider=provider)
            parked.set()
            raise worker.review.RoleReceiptPending('Fixed stop after paid nested request; local next tool not accepted yet.')
        return raw
    monkeypatch.setattr(transport._Provider,'tool_turn',after_paid)
    consume=worker._consume_job
    def suspend(root,job_id,**kwargs):
        if parked.is_set() and not restarted.is_set():return False
        return consume(root,job_id,**kwargs)
    monkeypatch.setattr(worker,'_consume_job',suspend)
    async def wait(predicate):
        until=monotonic()+40
        while monotonic()<until:
            jobs=worker.jobs(e.ws.root,project)
            if jobs and predicate(jobs[0]):return jobs[0]
            await asyncio.sleep(.025)
        raise AssertionError((jobs,calls,executions))
    def history(path,version,packet):
        with specialist_rounds.read_snapshot(path) as db:
            return specialist_rounds.history(db,['role_local_tools',version,'data',packet['binding']])
    def ledger():
        with e.ws.connection(readonly=True) as db:
            return {table:[tuple(row) for row in db.execute('SELECT * FROM '+table+' ORDER BY rowid')]
                    for table in ('model_grants','model_receipts','chain_model_links')}
    async def run():
        app=create_app();base=f'/api/v2/research-lab/projects/{project}/team-review'
        async with app.router.lifespan_context(app),httpx.AsyncClient(transport=httpx.ASGITransport(app=app),base_url='http://127.0.0.1') as client:
            version=(await client.get(base)).json()['review_version']
            assert (await client.post(base+'/jobs',json=dict(review_version=version,allow_role_projection=True))).status_code==202
            first=await wait(lambda job:parked.is_set() and job.state in ('waiting','needs_reconciliation'))
        assert parked.is_set() and not restarted.is_set()
        path=worker.review.context(e.ws.root,project)[3];packet=boundary['packet']
        original_tools=history(path,version,packet)
        assert [row['event']['op'] for row in original_tools]==['request','result']*2
        assert executions==['catalogue_discover','catalogue_inspect']
        before=ledger()
        paid=[row for row in before['model_receipts'] if json.loads(row[-1]).get('understanding')==third]
        assert len(paid)==1 and json.loads(paid[0][-1])['status']=='returned'
        paid_grant,paid_ticket=paid[0][:2]
        assert calls.count('data')==1 and calls.count('tool_data')==2
        if reuse_prefix:
            prefix=worker.review._resume_paid_tools
            initial=dict(tool_request=dict(op='catalogue_discover'))
            with pytest.raises(worker.review.PlatformExecutionBlocked):
                prefix(path,boundary['provider'],packet,second)
            with monkeypatch.context() as change:
                change.setattr(transport,'_known_reply',lambda *args,**kwargs:None)
                with pytest.raises(worker.review.PlatformExecutionBlocked):
                    prefix(path,boundary['provider'],packet,initial)
            # A paid tail cannot replace an earlier current source or its registration.
            for guard in ('require_current_result', 'validate_source'):
                with monkeypatch.context() as change:
                    def unavailable(*args,**kwargs):
                        raise ValueError('Fixed unavailable original tool source')
                    change.setattr(tools,guard,unavailable)
                    with pytest.raises(worker.review.PlatformExecutionBlocked):
                        prefix(path,boundary['provider'],packet,initial)
            # Uncertain tail transport returns to its actual ticket; tool_turn
            # must stop there without another send or a ledger mutation.
            recorded=paid[0][-1]
            unknown=dict(json.loads(recorded),status='unknown',transport_phase='authorized',understanding=None,content=None)
            with e.ws.connection() as db:
                db.execute('UPDATE model_receipts SET result=? WHERE grant_id=? AND request_key=?',
                    (json.dumps(unknown),paid_grant,paid_ticket))
            try:
                assert prefix(path,boundary['provider'],packet,initial)==(1,second,None)
                with pytest.raises(worker.review.RoleReceiptPending):
                    tool_turn(boundary['provider'],'data',packet,1,original_tools[-1]['event']['result'])
                assert calls.count('tool_data')==2
            finally:
                with e.ws.connection() as db:
                    db.execute('UPDATE model_receipts SET result=? WHERE grant_id=? AND request_key=?',
                        (recorded,paid_grant,paid_ticket))
            assert ledger()==before
        restarted.set();app=create_app();started=monotonic()
        async with app.router.lifespan_context(app):
            final=await wait(lambda job:job.state=='completed')
        assert final.job_id==first.job_id and final.chain_id==chain
        after=ledger()
        for table,rows in before.items():
            assert all(row in after[table] for row in rows),(table,'an original paid row changed')
        for grant_row in before['model_grants']:
            grant=json.loads(grant_row[1])
            identity=(grant.get('purpose'),grant['packet_hash'])
            old=[row[0] for row in before['model_grants'] if
                 (json.loads(row[1]).get('purpose'),json.loads(row[1])['packet_hash'])==identity]
            new=[row[0] for row in after['model_grants'] if
                 (json.loads(row[1]).get('purpose'),json.loads(row[1])['packet_hash'])==identity]
            assert new==old,'restart granted the same old wire another authorization'
        assert [row for row in after['model_receipts'] if row[1]==paid_ticket]==paid
        assert len([row for row in after['model_grants'] if row[0]==paid_grant])==1
        elapsed=monotonic()-started
        assert calls.count('data')==1 and calls.count('tool_data')==3
        assert executions==['catalogue_discover','catalogue_inspect','library_metadata']
        assert repeated==([2] if reuse_prefix else [0,1,2])
        current_tools=history(path,version,packet)
        assert current_tools[:4]==original_tools and [row['event']['op'] for row in current_tools]==['request','result']*3
        with specialist_rounds.read_snapshot(path) as db:
            tasks=dispatch.status(db,version)['tasks'];assert len(tasks)==1
            assert next(iter(tasks.values()))['state']=='returned'
            assert len([row for row in dispatch._history(db,version) if row['event']['op']=='collect'])==1
        with e.ws.connection(readonly=True) as db:
            for table in ('flow_v2_approvals','flow_v2_starts'):
                assert db.execute('SELECT count(*) FROM '+table).fetchone()[0]==0
        (e.ws.root.parent/'nested-tool-restart-proof.json').write_text(json.dumps(dict(
            first=first.model_dump(),final=final.model_dump(),paid_ticket=paid_ticket,paid_grant=paid_grant,
            original_model_rows_unchanged=True,original_tool_pair_unchanged=True,calls=calls,executions=executions,
            recovery_accepted_turns=repeated,recovery_seconds=elapsed),indent=2),encoding='utf8')
    asyncio.run(run())
