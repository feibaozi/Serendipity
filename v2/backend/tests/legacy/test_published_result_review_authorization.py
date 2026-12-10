"""Explicit post-run review permission over an already calculated synthetic result."""
from copy import deepcopy
import json
import pytest
from app.api import research_lab as api,research_result_transport as transport
from app.research_lab import execution,chain_budget,result_review_handoff
from app.research_lab.planning import canonical,seal
from test_registered_table_run_results import table_result,env


def test_published_result_review_has_a_separate_explicit_post_route():
    assert any(route.path.endswith('/runs/{approval_id}/team-result-review') and 'POST' in route.methods for route in api.router.routes)


@pytest.fixture
def published(table_result,request):
    e=table_result
    e.chain=chain_budget.ResearchChain(e.ws).create(e.project,chain_budget.TEAM_OBSERVATION_LIMITS,
        confirmed_by=e.f.owner,ttl_seconds=getattr(request,'param',600),mode='live',team_authorization='a'*64)
    with e.ws.connection() as db:
        record=json.loads(db.execute('SELECT document FROM flow_v2_starts WHERE approval_id=?',(e.approval,)).fetchone()[0])
        record['attempt_binding']={key:e.attempt[key] for key in ('attempt_id','fingerprint','inputs')}
        record.update(chain_id=e.chain,round_number=1,mode='live')
        db.execute('UPDATE flow_v2_starts SET document=? WHERE approval_id=?',(canonical(record),e.approval))
        db.execute('INSERT INTO flow_proposals VALUES(?,?,?,?,?)',('fixed-formal-proposal',e.project,0,e.plan['source_hash'],
            canonical(dict(understanding=dict(original_text='Published synthetic-result review engineering fixture.')))))
        result_review_handoff.enqueue(db,e.project,record,enabled=False)
    e.url=f'/projects/{e.project}/runs/{e.approval}/team-result-review'
    e.scope=dict(confirm_projection=True,max_calls=None,max_tokens=None,max_cost_micros=None,
        confirm_table_projection=True,plan_hash=e.plan['plan_hash'],program_hash=seal(e.plan['execution_spec']['program']),
        table_columns=['other'],table_row_limit=600)
    return e


def ledger(e):
    with e.ws.connection(readonly=True) as db:
        return {table:db.execute('SELECT * FROM '+table+' ORDER BY rowid').fetchall() for table in
            ('flow_v2_plans','flow_v2_approvals','chain_compute_links','model_grants','model_receipts')}


def test_post_authorizes_only_original_attempt_and_is_scope_idempotent(published,monkeypatch):
    e=published
    monkeypatch.setattr(execution,'execute',lambda *a,**k:pytest.fail('Post-run review recalculated the result'))
    before=ledger(e)
    with e.ws.connection(readonly=True) as db:
        original_record=json.loads(db.execute('SELECT document FROM flow_v2_starts WHERE approval_id=?',(e.approval,)).fetchone()[0])
    original_files={str(p):execution.digest(p) for p in e.directory.rglob('*') if p.is_file()}
    before_get=e.client.get(e.url)
    assert before_get.status_code==200,before_get.text
    assert before_get.json()['authorization']==dict(released=False,can_authorize=True,handoff_state='unavailable',release_hash=None,blocked_reason=None)
    first=e.client.post(e.url,json=e.scope)
    assert first.status_code==201,first.text
    saved=first.json()
    assert saved['created'] and saved['attempt_id']==e.attempt['attempt_id'] and saved['plan_hash']==e.plan['plan_hash']
    assert saved['authorization']['released'] and not saved['authorization']['can_authorize']
    with e.ws.connection(readonly=True) as db:
        original=db.execute('SELECT document FROM flow_v2_starts WHERE approval_id=?',(e.approval,)).fetchone()[0]
        assert db.execute('SELECT count(*) FROM flow_v2_starts').fetchone()[0]==1
    assert {key:value for key,value in json.loads(original).items() if key!='result_review_release'}==original_record
    assert original_files=={str(p):execution.digest(p) for p in e.directory.rglob('*') if p.is_file()}
    import time
    time.sleep(1.05)
    again=e.client.post(e.url,json=e.scope)
    assert again.status_code==200,again.text
    assert again.json()==dict(saved,created=False)
    with e.ws.connection(readonly=True) as db:
        assert db.execute('SELECT document FROM flow_v2_starts WHERE approval_id=?',(e.approval,)).fetchone()[0]==original
    assert ledger(e)==before
    conflict=e.client.post(e.url,json=dict(e.scope,table_columns=['value']))
    assert conflict.status_code==409 and conflict.json()['detail']=='result_review_scope_conflict'
    assert e.client.get(e.url).json()['authorization']['released']


@pytest.mark.parametrize('change',['old','row_limit','columns','program','source','table'])
def test_post_denials_leave_original_unavailable_release_absent(published,monkeypatch,change):
    e=published
    payload=deepcopy(e.scope)
    if change=='old':payload={key:value for key,value in payload.items() if key in ('confirm_projection','max_calls','max_tokens','max_cost_micros')}
    elif change=='row_limit':payload['table_row_limit']=599
    elif change=='columns':payload['table_columns']=['unapproved']
    elif change=='program':payload['program_hash']='b'*64
    elif change=='source':e.f.register_dataset(e.f._source(e.plan['dataset_id']).model_copy(update={'research_allowed':False}))
    else:(e.directory/'published/result_table.parquet').write_bytes(b'changed')
    monkeypatch.setattr(execution,'execute',lambda *a,**k:pytest.fail('Denied projection calculated'))
    response=e.client.post(e.url,json=payload)
    assert response.status_code in (409,422),response.text
    with e.ws.connection(readonly=True) as db:
        record=json.loads(db.execute('SELECT document FROM flow_v2_starts WHERE approval_id=?',(e.approval,)).fetchone()[0])
        assert 'result_review_release' not in record
        assert db.execute('SELECT state FROM result_review_handoffs WHERE approval_id=?',(e.approval,)).fetchone()[0]=='unavailable'


def test_resident_consumes_original_result_and_duplicate_claims_never_requeue(published,monkeypatch):
    import asyncio
    from threading import Event
    from time import monotonic
    import httpx
    from app.main import create_app
    from app.research_lab import model_channel
    e=published
    import traceback
    from app.research_lab import result_team_review as core
    def observed(label,method):
        def call(*args,**kwargs):
            try:return method(*args,**kwargs)
            except BaseException:
                with (e.ws.root.parent/'resident-error.txt').open('a',encoding='utf-8') as out:
                    out.write(label+'\n'+traceback.format_exc()+'\n')
                raise
        return call
    monkeypatch.setattr(transport.ResultTransport,'_send',observed('_send',transport.ResultTransport._send))
    monkeypatch.setattr(transport.ModelAccess,'invoke',observed('invoke',transport.ModelAccess.invoke))
    monkeypatch.setattr(transport.ModelAccess,'revoke',observed('revoke',transport.ModelAccess.revoke))
    monkeypatch.setattr(core,'collect',observed('collect',core.collect))
    monkeypatch.setattr(execution,'execute',lambda *a,**k:pytest.fail('Review recomputed the successful result'))
    entered,release=Event(),Event()
    wires=[]
    def sender(route,packet,output,*,before_send,build_messages):
        before_send()
        wires.append(deepcopy(packet))
        if 'choices' in packet:
            assert packet['question']=='Published synthetic-result review engineering fixture.'
            raw={key:list(value) for key,value in packet['choices'].items()}
        else:
            role='data' if len(wires)==1 else 'method'
            if role=='data':
                entered.set()
                assert release.wait(35),'Original claimed review was not released.'
            assert packet['output']['projected_columns']==['other']
            assert len(packet['output']['values'])==600
            raw=dict(status='ok',opinion=role+' checked the original scoped result.',
                refs=['source','output'] if role=='data' else ['program','output','limitations'],unresolved=[])
        return dict(content=json.dumps(raw),finish_reason='stop',usage=None)
    monkeypatch.setattr(model_channel,'send_once',sender)
    base=f'/api/v2/research-lab/projects/{e.project}/runs/{e.approval}/team-result-review'
    async def wait(predicate):
        deadline=monotonic()+35
        while monotonic()<deadline:
            if predicate():return
            await asyncio.sleep(.025)
        raise AssertionError(dict(calls=len(wires)))
    async def run():
        app=create_app()
        try:
            async with app.router.lifespan_context(app):
                async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app),base_url='http://127.0.0.1') as client:
                    response=await client.post(base,json=e.scope)
                    assert response.status_code==201,response.text
                    await wait(entered.is_set)
                    view=(await client.get(base)).json()
                    assert view['authorization']['handoff_state']=='claimed'
                    duplicate=await client.post(base,json=e.scope)
                    assert duplicate.status_code==200 and not duplicate.json()['created'],duplicate.text
                    assert duplicate.json()['authorization']['handoff_state']=='claimed'
                    release.set()
                    while True:
                        view=(await client.get(base)).json()
                        if view['authorization']['handoff_state']=='returned':break
                        if monotonic()>deadline:raise AssertionError(view)
                        await asyncio.sleep(.025)
                    assert view['state']=='reviewed' and view['summary']
                    final=await client.post(base,json=e.scope)
                    assert final.status_code==200 and final.json()['authorization']['handoff_state']=='returned'
                    assert len(wires)==3
                    (e.ws.root.parent/'published-review-resident-proof.json').write_text(json.dumps(
                        dict(first=response.json(),final=final.json(),view=view,calls=len(wires)),indent=2),encoding='utf-8')
        finally:release.set()
    deadline=monotonic()+45
    asyncio.run(run())


def test_persistent_permission_projection_is_readonly_and_not_a_transport_lease_renewal(published,monkeypatch):
    from app.research_lab.planning import ResearchWorkspace
    from app.research_lab.flow_v2 import ResearchFlowV2
    from test_research_lab_dialogue_u2 import ROUTE
    e=published
    with pytest.raises(ValueError):transport.authorized_table_projection(e.ws.root,e.project,e.approval,route=ROUTE)
    actual_release=transport.ResultTransport.release
    monkeypatch.setattr(transport.ResultTransport,'release',lambda provider:dict(actual_release(provider),issued=int(transport.time.time())-700))
    first=e.client.post(e.url,json=e.scope)
    assert first.status_code==201,first.text
    with e.ws.connection() as db:
        db.execute("UPDATE result_review_handoffs SET state='failed' WHERE approval_id=?",(e.approval,))
    before={str(p):execution.digest(p) for p in e.ws.root.rglob('*') if p.is_file()}
    monkeypatch.setattr(ResearchWorkspace,'__init__',lambda *a,**k:pytest.fail('Readonly projection initialized storage'))
    monkeypatch.setattr(ResearchFlowV2,'__init__',lambda *a,**k:pytest.fail('Readonly projection initialized flow'))
    projection=transport.authorized_table_projection(e.ws.root,e.project,e.approval,route=ROUTE)
    assert projection['permission_ref']==first.json()['authorization']['release_hash']
    assert projection['scope_binding']['table_columns']==['other']
    assert projection['handoff_state']=='failed' and projection['review_state']=='partial'
    assert len(projection['projection']['output']['values'])==600
    assert 'table_preview' not in projection['projection']
    assert before=={str(p):execution.digest(p) for p in e.ws.root.rglob('*') if p.is_file()}



def test_failed_result_get_stays_not_applicable_and_never_offers_authorization(published):
    e=published
    with e.ws.connection() as db:
        record=json.loads(db.execute('SELECT document FROM flow_v2_starts WHERE approval_id=?',(e.approval,)).fetchone()[0])
        record['status']='failed'
        db.execute('UPDATE flow_v2_starts SET document=? WHERE approval_id=?',(canonical(record),e.approval))
    response=e.client.get(e.url)
    assert response.status_code==200,response.text
    assert response.json()['state']=='not_applicable'
    assert response.json()['authorization']==dict(released=False,can_authorize=False,handoff_state=None,release_hash=None,blocked_reason=None)
    denied=e.client.post(e.url,json=e.scope)
    assert denied.status_code==409



@pytest.mark.parametrize('published',[1],indirect=True)
def test_fresh_chain_real_expiry_blocks_new_authorization_without_extending_it(published):
    import time
    e=published
    deadline=time.monotonic()+3
    while chain_budget.project_status(e.ws.root,e.project)['chain']['effective_state']!='expired':
        assert time.monotonic()<deadline
        time.sleep(.02)
    view=e.client.get(e.url)
    assert view.status_code==200,view.text
    assert not view.json()['authorization']['can_authorize']
    assert view.json()['authorization']['blocked_reason']=='result_review_chain_expired'
    denied=e.client.post(e.url,json=e.scope)
    assert denied.status_code==409 and denied.json()['detail']=='result_review_chain_expired'
    with e.ws.connection(readonly=True) as db:
        record=json.loads(db.execute('SELECT document FROM flow_v2_starts WHERE approval_id=?',(e.approval,)).fetchone()[0])
        assert 'result_review_release' not in record


def test_explicit_chain_stop_keeps_scope_but_blocks_new_projection_turns(published):
    from test_research_lab_dialogue_u2 import ROUTE
    e=published
    granted=e.client.post(e.url,json=e.scope)
    assert granted.status_code==201,granted.text
    chain=chain_budget.project_status(e.ws.root,e.project)['chain']
    stopped=e.client.post(f'/projects/{e.project}/chain/stop',json=dict(state_hash=chain['state_hash'],
        reason='user_stop',detail='Stop this isolated engineering chain.',confirm_stop=True))
    assert stopped.status_code==200,stopped.text
    view=e.client.get(e.url).json()['authorization']
    assert view['released'] and not view['can_authorize']
    assert view['blocked_reason']=='result_review_chain_user_stop'
    assert view['release_hash']==granted.json()['authorization']['release_hash']
    with pytest.raises(ValueError,match='result_review_chain_user_stop'):
        transport.authorized_table_projection(e.ws.root,e.project,e.approval,route=ROUTE)
