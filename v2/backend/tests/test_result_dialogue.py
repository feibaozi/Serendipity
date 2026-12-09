"""Dialogue ticket/HTTP tests with an explicit fixed permission adapter.
These do not substitute for the real published-run projection integration.
"""
import asyncio
from copy import deepcopy
import getpass,json,sqlite3
import httpx
import pytest
from app.research_lab.chain_budget import ResearchChain,TEAM_OBSERVATION_LIMITS
from test_research_lab_dialogue_u2 import env,ROUTE
from test_published_result_review_authorization import published
from test_registered_table_run_results import table_result


@pytest.fixture
def chat(env,monkeypatch):
    from app.research_lab import result_dialogue as module
    from app.api import research_role_transport as transport
    from app.main import create_app
    project=env.f.create('Delivered-result engineering dialogue.')
    chain=ResearchChain(env.ws).create(project,TEAM_OBSERVATION_LIMITS,confirmed_by=getpass.getuser(),ttl_seconds=600,mode='live',team_authorization='a'*64)
    approval='a'*32
    auth=dict(identity=dict(project_id=project,approval_id=approval,plan_hash='b'*64,attempt_id='c'*32),
        scope_binding=dict(plan_hash='b'*64,program_hash='d'*64,table_columns=['value'],table_row_limit=1),
        permission_ref='e'*64,chain_id=chain,round_number=1,review_state='pending',handoff_state='pending',
        projection=dict(question='Delivered-result engineering dialogue.',output=dict(projected_columns=['value'],values=[dict(value=2.0)])))
    state=dict(auth=auth,available=True,unknown=False,bad_refs=False,calls=[],packets=[])
    def projection(*args,**kwargs):
        if not state['available']:raise ValueError('explicit published table projection permission required')
        return deepcopy(state['auth'])
    monkeypatch.setattr(module,'_projection',projection)
    monkeypatch.setattr(module,'_identity',lambda *args:(deepcopy(auth['identity']),True))
    def sender(route,packet,output,*,before_send,build_messages):
        with env.f._write():
            pass
        with sqlite3.connect(env.ws.db_path) as db:
            db.execute('BEGIN IMMEDIATE');db.rollback()
        before_send();state['calls'].append('send')
        messages=build_messages(packet)
        state['packets'].append(json.loads(messages[1]['content']))
        if state['unknown']:raise OSError('Fixed transport unknown')
        value=dict(answer='The delivered output is bounded by the approved scope.',refs=['foreign' if state['bad_refs'] else 'result:output'],next_step='answer',reason='Use existing delivered evidence; no new computation.')
        return dict(content=json.dumps(value),finish_reason='stop',usage=None)
    monkeypatch.setattr(transport.model_channel,'send_once',sender)
    app=create_app();base=f'/api/v2/research-lab/projects/{project}/runs/{approval}/dialogue'
    def request(method,body=None):
        async def run():
            async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app),base_url='http://127.0.0.1') as client:
                return await client.request(method,base,**({'json':body} if body is not None else {}))
        return asyncio.run(run())
    state.update(env=env,project=project,approval=approval,request=request)
    return state


def test_two_persistent_turns_and_same_id_retry_do_not_change_research(chat):
    s=chat;e=s['env'];before=e.f.read(s['project'])
    first=s['request']('POST',dict(request_id='1'*32,question='Explain the delivered scope.'))
    assert first.status_code==200,first.text
    assert first.json()['turn']['status']=='returned'
    assert s['request']('POST',dict(request_id='1'*32,question='Explain the delivered scope.')).json()==first.json()
    second=s['request']('POST',dict(request_id='2'*32,question='State the remaining limits.'))
    assert second.status_code==200,second.text
    panel=s['request']('GET').json()
    assert len(panel['turns'])==2 and panel['attempt_id']=='c'*32 and panel['plan_hash']=='b'*64
    assert len(s['calls'])==2
    assert s['packets'][1]['context'][0]['answer']==first.json()['turn']['reply']['answer']
    wire=json.dumps(s['packets']);assert str(e.ws.root) not in wire and 'grant_id' not in wire and 'raw' not in wire
    assert e.f.read(s['project'])==before
    with e.ws.connection(readonly=True) as db:
        assert db.execute('select count(*) from flow_v2_starts').fetchone()[0]==0
        assert db.execute('select count(*) from flow_v2_approvals').fetchone()[0]==0


def test_unknown_original_turn_is_not_resent_and_independent_question_can_run(chat):
    s=chat;s['unknown']=True
    body=dict(request_id='1'*32,question='Explain the delivered scope.')
    first=s['request']('POST',body)
    assert first.status_code==200 and first.json()['turn']['status']=='unknown',first.text
    assert s['request']('POST',body).json()==first.json()
    assert s['request']('GET').json()['turns'][0]['status']=='unknown'
    s['unknown']=False
    assert s['request']('POST',dict(request_id='2'*32,question='State the remaining limits.')).json()['turn']['status']=='returned'
    assert len(s['calls'])==2


def test_same_request_id_cannot_change_question(chat):
    s=chat
    assert s['request']('POST',dict(request_id='1'*32,question='Explain scope.')).status_code==200
    assert s['request']('POST',dict(request_id='1'*32,question='A different question.')).status_code==409
    assert len(s['calls'])==1


def test_missing_scope_has_specific_read_only_panel_and_zero_sends(chat):
    s=chat;s['available']=False
    panel=s['request']('GET')
    assert panel.status_code==200 and not panel.json()['available'] and panel.json()['code']=='projection_permission_required'
    response=s['request']('POST',dict(request_id='1'*32,question='Explain scope.'))
    assert response.status_code==409 and not s['calls']


def test_forged_reference_is_rejected_on_the_original_ticket(chat):
    s=chat;s['bad_refs']=True
    body=dict(request_id='1'*32,question='Explain scope.')
    response=s['request']('POST',body)
    assert response.status_code==200 and response.json()['turn']['status']=='rejected',response.text
    assert response.json()['turn']['reply'] is None
    assert s['request']('POST',body).json()==response.json() and len(s['calls'])==1


def test_local_paths_are_diagnosed_before_any_model_grant(chat):
    s=chat
    response=s['request']('POST',dict(request_id='1'*32,question=r'Explain C:\private\sequence.parquet'))
    assert response.status_code==409 and response.json()['detail']['code']=='question_contains_local_path'
    assert not s['calls'] and not s['request']('GET').json()['turns']


def test_known_paid_reply_remains_readable_after_scope_revocation(chat):
    s=chat;body=dict(request_id='1'*32,question='Explain scope.')
    original=s['request']('POST',body).json()
    s['available']=False
    assert s['request']('POST',body).json()==original
    panel=s['request']('GET').json()
    assert not panel['available'] and panel['turns'][0]==original['turn']
    assert s['request']('POST',dict(request_id='2'*32,question='Another question.')).status_code==409
    assert len(s['calls'])==1


def test_same_scope_visible_history_is_not_silently_cut_after_six_turns(chat):
    s=chat
    for index in range(8):
        response=s['request']('POST',dict(request_id=f'{index+1:032x}',question=f'Explain permitted item {index+1}.'))
        assert response.status_code==200,response.text
    assert len(s['packets'][-1]['context'])==7
    assert len(s['request']('GET').json()['turns'])==8


def test_damaged_actual_artifact_preserves_paid_question_and_marks_new_sending_blocked(published,monkeypatch):
    from app.main import create_app
    from app.api import research_role_transport as transport
    e=published
    import threading
    errors=[]
    def trace(frame,event,arg):
        if event=='exception' and frame.f_code.co_filename.endswith('research_result_transport.py'):
            errors.append((frame.f_code.co_name,type(arg[1]).__name__,str(arg[1])))
        return trace
    threading.settrace(trace)
    try:permission=e.client.post(e.url,json=e.scope)
    finally:threading.settrace(None)
    assert permission.status_code==201,(permission.text,errors)
    calls=[]
    def sender(route,packet,output,*,before_send,build_messages):
        before_send();calls.append(packet)
        return dict(content=json.dumps(dict(answer='The permitted delivered column is the evidence boundary.',refs=['result:output'],next_step='answer',reason='No other columns were authorized.')),finish_reason='stop',usage=None)
    monkeypatch.setattr(transport.model_channel,'send_once',sender)
    app=create_app();base=f'/api/v2/research-lab/projects/{e.project}/runs/{e.approval}/dialogue'
    def request(method,body=None):
        async def run():
            async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app),base_url='http://127.0.0.1') as client:
                return await client.request(method,base,**({'json':body} if body is not None else {}))
        return asyncio.run(run())
    original=request('POST',dict(request_id='1'*32,question='Explain the delivered column boundary.'))
    assert original.status_code==200 and original.json()['turn']['status']=='returned',original.text
    (e.directory/'published/result_table.parquet').write_bytes(b'damaged output')
    panel=request('GET')
    assert panel.status_code==200,panel.text
    assert panel.json()['turns']==[original.json()['turn']]
    assert not panel.json()['available'] and panel.json()['code']=='projection_scope_changed'
    assert len(calls)==1
