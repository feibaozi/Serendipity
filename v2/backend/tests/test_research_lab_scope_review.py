from concurrent.futures import ThreadPoolExecutor
import getpass
import json
import pytest
from test_research_lab_action_history import env,case
from app.research_lab.planning import canonical,seal
from app.research_lab.chain_budget import ResearchChain
from app.research_lab.followup import scope_review as scopes, step_handoff as steps, action_history
from app.research_lab.followup.round_preview import coordinate
from app.research_lab.followup import scope_state


@pytest.fixture
def scoped(env,monkeypatch):
    ws,h,receipt,client=env
    source=dict(dataset_id='d',calendar=['2025-01-01'],symbols=['X'],research_allowed=True,external_allowed=False)
    session=dict(dataset_id='d',original_text='Original question',epoch=0)
    with ws.connection() as c:
        c.executescript('''CREATE TABLE flow_sources(dataset_id TEXT PRIMARY KEY,document TEXT);
            CREATE TABLE flow_sessions(project_id TEXT PRIMARY KEY,owner TEXT,document TEXT);
            CREATE TABLE flow_v2_starts(approval_id TEXT PRIMARY KEY,document TEXT);
            CREATE TABLE model_receipts(grant_id TEXT,request_key TEXT,token_charge INTEGER,cost_charge INTEGER,result TEXT);''')
        c.execute('INSERT INTO flow_sources VALUES (?,?)',('d',canonical(source)))
        c.execute('INSERT INTO flow_sessions VALUES (?,?,?)',('p',getpass.getuser(),canonical(session)))
    h['provenance']['source_hash']=seal(source)
    monkeypatch.setattr(scopes,'read_handoff',lambda *a:h)
    monkeypatch.setattr(scopes,'read_dialogue',lambda *a:session)
    chain=ResearchChain(ws).create('p',dict(model_calls=1,tokens=100,cost_micros=100,
        compute_attempts=1,rounds=2),confirmed_by=getpass.getuser(),ttl_seconds=600,mode='simulation')
    def preview(*args):
        state=action_history.panel(ws.root,'p','ap')
        return coordinate(dict(handoff_hash=h['handoff_hash'],context_hash=None,history=state['entries'],
            targets=state['targets'],existing_view=h['evidence']['existing_view'],
            budget=scopes.budget_state(ws.root,'p'),method_admissions={}))
    monkeypatch.setattr(steps,'read_preview',preview)
    return ws,h,receipt,client,chain,session


def body(scoped):
    ws,h,_,_,_,_=scoped
    target=action_history.targets(ws.root,'p','ap')[0]
    return dict(target_hash=target['target_hash'],dataset_id='d',round_number=1,scope=dict(
        question_hash=seal(target['action']['target_question']),source_hash=h['provenance']['source_hash'],
        symbols=['X'],tools=['read_evidence','ask_user','prepare_plan'],methods=[]))


def confirmed(scoped,**changes):
    ws=scoped[0];request=body(scoped);request.update(changes)
    p=scopes.prepare(ws.root,'p','ap',request)
    return dict(request,preview_hash=p['preview_hash'],previous_record_hash=None,confirm_scope=True)


def test_get_preview_and_explicit_duplicate_confirmation(scoped):
    ws,_,_,client,_,_=scoped
    before=ws.db_path.read_bytes()
    assert not client.get('/research-lab/projects/p/runs/ap/followup/scope').json()['valid']
    form=client.get('/research-lab/projects/p/runs/ap/followup/scope/form')
    assert form.status_code==200,form.text
    assert form.json()['targets'][0]['question_hash']==body(scoped)['scope']['question_hash']
    assert form.json()['sources'][0]['dataset_id']=='d'
    request=body(scoped)
    p=client.post('/research-lab/projects/p/runs/ap/followup/scope/preview',json=request)
    assert p.status_code==200,p.text
    assert ws.db_path.read_bytes()==before
    data=dict(request,preview_hash=p.json()['preview_hash'],previous_record_hash=None,confirm_scope=True)
    url='/research-lab/projects/p/runs/ap/followup/scope/confirm'
    first=client.post(url,json=data)
    assert first.status_code==200,first.text
    assert client.post(url,json=data).json()==first.json()
    assert not first.json()['authorized_to_execute'] and not first.json()['external_allowed']
    before=ws.db_path.read_bytes()
    assert scopes.status(ws.root,'p','ap')['valid']
    assert ws.db_path.read_bytes()==before
    from test_research_lab_action_history import decision
    action_history.record(ws,'p','ap',decision(scoped[:4]),operator=getpass.getuser())
    before=ws.db_path.read_bytes()
    assert scopes.form(ws.root,'p','ap')['targets']==[]
    assert ws.db_path.read_bytes()==before


def test_scope_required_then_existing_handoff_and_no_ledger_change(scoped):
    ws,_,_,_,_,_=scoped
    assert steps.panel(ws.root,'p','ap')['options']==[]
    original=scopes.budget_state(ws.root,'p')
    review=scopes.confirm(ws,'p','ap',confirmed(scoped),operator=getpass.getuser())
    panel=steps.panel(ws.root,'p','ap');assert len(panel['options'])==1
    request=dict(decision_hash=panel['preview']['decision_hash'],target_hash=panel['options'][0]['target_hash'],confirm_handoff=True)
    first=steps.handoff(ws,'p','ap',request,operator=getpass.getuser())
    assert first==steps.handoff(ws,'p','ap',request,operator=getpass.getuser())
    assert first['scope_record_hash']==review['record_hash']
    assert not first['authorized_to_execute'] and first['destination']['kind']=='existing_result'
    assert scopes.budget_state(ws.root,'p')==original


def test_concurrent_confirm_is_single_record(scoped):
    ws=scoped[0];data=confirmed(scoped)
    with ThreadPoolExecutor(2) as p:
        records=list(p.map(lambda _:scopes.confirm(ws,'p','ap',data,operator=getpass.getuser()),range(2)))
    assert records[0]==records[1]
    with ws.connection(readonly=True) as c:
        assert c.execute('SELECT count(*) FROM research_scope_reviews').fetchone()[0]==1


@pytest.mark.parametrize('change',['scope','target','source','question','owner','confirmation','preview','round'])
def test_invalid_confirmation_never_writes(scoped,change):
    ws,h,_,_,_,_=scoped;data=confirmed(scoped);operator=getpass.getuser()
    if change=='scope':data['scope']['symbols']=['Y']
    elif change=='target':data['target_hash']='e'*64
    elif change=='source':data['scope']['source_hash']='e'*64
    elif change=='question':data['scope']['question_hash']='e'*64
    elif change=='owner':operator='other'
    elif change=='confirmation':data['confirm_scope']=False
    elif change=='round':data['round_number']=3
    else:data['preview_hash']='e'*64
    before=ws.db_path.read_bytes()
    with pytest.raises((ValueError,PermissionError)):scopes.confirm(ws,'p','ap',data,operator=operator)
    assert before==ws.db_path.read_bytes()


def test_revised_scope_invalidates_selection_and_old_confirm(scoped):
    ws=scoped[0];firstbody=confirmed(scoped)
    first=scopes.confirm(ws,'p','ap',firstbody,operator=getpass.getuser())
    old=steps.panel(ws.root,'p','ap')
    newbody=confirmed(scoped,round_number=2);newbody['previous_record_hash']=first['record_hash']
    scopes.confirm(ws,'p','ap',newbody,operator=getpass.getuser())
    with pytest.raises(ValueError):scopes.confirm(ws,'p','ap',firstbody,operator=getpass.getuser())
    with pytest.raises(ValueError,match='changed'):steps.handoff(ws,'p','ap',dict(decision_hash=old['preview']['decision_hash'],
        target_hash=old['options'][0]['target_hash'],confirm_handoff=True),operator=getpass.getuser())


def test_question_context_or_source_change_invalidates_review(scoped):
    ws,h,_,_,_,session=scoped
    scopes.confirm(ws,'p','ap',confirmed(scoped),operator=getpass.getuser())
    session['epoch']=1
    assert not scopes.status(ws.root,'p','ap')['valid']
    assert steps.panel(ws.root,'p','ap')['options']==[]


def test_original_chain_links_are_read_without_recharging(scoped):
    ws,_,_,_,chain,_=scoped
    with ws.connection() as c:
        c.execute('INSERT INTO model_receipts VALUES (?,?,?,?,?)',('g','r',10,2,canonical(dict(status='returned',usage={'total_tokens':10}))))
        c.execute('INSERT INTO chain_model_links VALUES (?,?,?,?,?)',(chain,'g','r','p',1))
    before=ws.db_path.read_bytes();state=scopes.budget_state(ws.root,'p')
    assert state['used_rounds']==[1] and state['remaining']['tokens']==90
    assert state['remaining']['cost_micros']==98 and state['remaining']['model_calls']==0
    assert ws.db_path.read_bytes()==before
    with ws.connection() as c:c.execute('UPDATE model_receipts SET result=?',(canonical(dict(status='unknown',usage=None)),))
    assert scopes.budget_state(ws.root,'p')['unknown']


@pytest.mark.parametrize('run_status,execution_status,expected',[
    ('dispatching','running','pending'),('dispatching',None,'unknown'),
    ('dispatching','failed','failed'),('succeeded',None,'succeeded'),
    ('failed',None,'failed'),('cancelled',None,'cancelled')])
def test_candidate_attempt_reads_existing_run_projection(scoped,monkeypatch,run_status,execution_status,expected):
    ws=scoped[0]
    target=action_history.targets(ws.root,'p','ap')[0]
    target['action']=dict(target['action'],kind='new_experiment',evidence_view=None,method_id='daily_volume_association_v1')
    key=seal(dict(handoff_hash=target['handoff_hash'],action=target['action']))
    child=seal(dict(candidate_key=key,owner=getpass.getuser()))[:32]
    candidate=dict(candidate_key=key,parent=dict(project_id='p',request_hash=target['request_hash'],handoff_hash=target['handoff_hash']))
    candidate['candidate_hash']=seal(candidate)
    with ws.connection() as c:
        c.execute('CREATE TABLE next_plan_candidates(project_id TEXT,owner TEXT,document TEXT)')
        c.execute('INSERT INTO next_plan_candidates VALUES (?,?,?)',(child,getpass.getuser(),canonical(dict(candidate=candidate))))
    seen=[]
    def read(root,project):
        seen.append(project)
        return dict(items=[dict(approval_id='child-approval',status=run_status,execution_status=execution_status)])
    monkeypatch.setattr(scope_state,'read_runs',read)
    before=ws.db_path.read_bytes()
    result=scope_state.candidate_attempt(ws.root,'p',target)
    assert result['state']==expected and seen==[child] and ws.db_path.read_bytes()==before
    with ws.connection() as c:c.execute('UPDATE next_plan_candidates SET owner=?',('other',))
    with pytest.raises(ValueError):scope_state.candidate_attempt(ws.root,'p',target)


def test_parent_result_is_not_candidate_attempt(scoped,monkeypatch):
    ws=scoped[0];target=action_history.targets(ws.root,'p','ap')[0]
    monkeypatch.setattr(scope_state,'read_runs',lambda *a:pytest.fail('must not inspect parent attempt'))
    assert scope_state.candidate_attempt(ws.root,'p',target)['state']=='none'
    target['action']=dict(target['action'],kind='new_experiment')
    assert scope_state.candidate_attempt(ws.root,'p',target)['state']=='none'


def test_prepare_plan_gate_keeps_parameters_pending_and_uses_chain_stop(scoped,monkeypatch):
    from app.research_lab import data_catalogue
    ws,_,receipt,_,chain,_=scoped
    raw=json.loads(receipt['raw_response']);raw['proposals'][0].update(kind='new_experiment',
        evidence_view=None,method_id='daily_volume_association_v1');receipt['raw_response']=json.dumps(raw)
    request=body(scoped)
    request['scope']['methods']=[dict(method_id='daily_volume_association_v1',parameters={'threshold':dict(minimum=1.0,maximum=3.0)})]
    p=scopes.prepare(ws.root,'p','ap',request)
    scopes.confirm(ws,'p','ap',dict(request,preview_hash=p['preview_hash'],previous_record_hash=None,confirm_scope=True),operator=getpass.getuser())
    monkeypatch.setattr(data_catalogue,'read_capability',lambda *a:dict(facts_state='current',method_admissions=[dict(method_id='daily_volume_association_v1',ready=True)]))
    target=action_history.targets(ws.root,'p','ap')[0]
    state=scopes.gate(ws.root,'p','ap',target)
    assert state['can_handoff'] and state['parameters_pending'] and not state['authorized_to_execute']
    assert 'human_approval' in state['required_confirmations']
    ResearchChain(ws).stop(chain,'user_stop','Synthetic stop')
    state=scopes.gate(ws.root,'p','ap',target)
    assert not state['can_handoff'] and 'chain_stopped' in state['blockers']


def test_source_and_chain_binding_drift_invalidates_scope(scoped):
    ws=scoped[0];scopes.confirm(ws,'p','ap',confirmed(scoped),operator=getpass.getuser())
    with ws.connection() as c:
        c.execute('UPDATE chain_members SET binding=?',('wrong',))
    assert scopes.budget_state(ws.root,'p')['state']=='scope_changed'
    with ws.connection() as c:
        c.execute('UPDATE flow_sources SET document=?',(canonical(dict(symbols=['X','Y'],research_allowed=True,external_allowed=False)),))
    assert not scopes.status(ws.root,'p','ap')['valid']
