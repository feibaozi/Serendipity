import json
import pandas as pd
import pytest
from app.research_lab.planning import ResearchWorkspace, DatasetCapability
from app.research_lab.execution import digest
from app.research_lab.flow import ResearchFlow
from app.research_lab.model_channel import messages

ROUTE=dict(model='deepseek-flash',endpoint='https://api.deepseek.com/v1',max_output=4096,input_price='1',output_price='3',extra_params={})
CARD=dict(original_text='放量后收益如何',question='放量与5日收益关联',purpose='association',symbols=['X'],signal='volume_ratio_20',
          outcome='adjusted_close_return_5',decision_time='after_close',research_mode='retrospective')

def setup(tmp_path,monkeypatch,external=True):
    monkeypatch.setattr('app.research_lab.flow.getpass.getuser',lambda:'local-owner')
    ws=ResearchWorkspace(tmp_path/'lab')
    path=ws.root/'input.parquet';days=pd.bdate_range('2025-01-01',periods=45).strftime('%Y-%m-%d').tolist()
    pd.DataFrame([dict(stock_code='X',trade_date=d,volume=100.,close=10.,adj_factor=1.) for d in days]).to_parquet(path)
    data=DatasetCapability(dataset_id='synthetic',snapshot='input.parquet',sha256=digest(path),symbols=['X'],calendar=days,
                           available_time='unknown',volume_unit='lot',adjustment='close_times_factor',external_allowed=external)
    f=ResearchFlow(ws,ROUTE);f.register_dataset(data)
    project=f.create('放量后收益如何','synthetic')
    return f,project,data

def grant(f,p):
    return f.authorize_understanding(p,expected_epoch=f.read(p)['epoch'],max_tokens=30000,max_cost_micros=1000000,output_tokens=2000)

def respond(f,p,g,card=CARD,key='fixed'):
    return f.request_understanding(p,g,key,simulate=lambda *args:dict(content=json.dumps(card),finish_reason='stop',
                          model='synthetic',usage={'prompt_tokens':100,'completion_tokens':80}))

def test_proposal_review_confirm_are_separate(tmp_path,monkeypatch):
    f,p,_=setup(tmp_path,monkeypatch)
    monkeypatch.setattr('app.research_lab.execution.execute',lambda *args:pytest.fail('no computation'))
    r=respond(f,p,grant(f,p))
    assert f.read(p)['status']=='proposal_ready'
    with f.ws.connection(readonly=True) as c:
        assert c.execute('SELECT count(*) FROM revisions').fetchone()[0]==0
        assert c.execute('SELECT count(*) FROM confirmations').fetchone()[0]==0
    plan=f.prepare_plan(p,r['proposal_id'],expected_epoch=0)
    assert f.read(p)['status']=='awaiting_confirmation'
    a=f.confirm_plan(p,plan['plan_hash'],expected_epoch=0)
    assert a['confirmed_by']=='local-owner' and not a['execution_started']

def test_answer_context_invalidates_old_proposal_and_grant(tmp_path,monkeypatch):
    f,p,_=setup(tmp_path,monkeypatch);g=grant(f,p);r=respond(f,p,g)
    f.answer(p,'指过去20日两倍成交量',expected_epoch=0)
    with pytest.raises(ValueError,match='stale'):f.prepare_plan(p,r['proposal_id'],expected_epoch=1)
    with pytest.raises(ValueError,match='stale'):respond(f,p,g,key='new')
    packet=f.packet(p)
    assert packet['context']['answers']==['指过去20日两倍成交量']
    assert packet['original_text']=='放量后收益如何'

def test_pending_question_blocks_confirmation(tmp_path,monkeypatch):
    f,p,_=setup(tmp_path,monkeypatch)
    r=respond(f,p,grant(f,p),dict(CARD,signal='unresolved',open_questions=['放量阈值是什么？']))
    plan=f.prepare_plan(p,r['proposal_id'],expected_epoch=0)
    with pytest.raises(ValueError,match='not executable'):f.confirm_plan(p,plan['plan_hash'],expected_epoch=0)

def test_source_permissions_are_not_supplied_by_client(tmp_path,monkeypatch):
    f,p,d=setup(tmp_path,monkeypatch,external=False)
    with pytest.raises(ValueError,match='external'):grant(f,p)
    with pytest.raises(TypeError):f.authorize_understanding(p,expected_epoch=0,external_allowed=True)
    with pytest.raises(TypeError):f.confirm_plan(p,'fake',expected_epoch=0,confirmed_by='model')

def test_permission_revocation_blocks_existing_grant(tmp_path,monkeypatch):
    f,p,d=setup(tmp_path,monkeypatch);g=grant(f,p)
    f.register_dataset(d.model_copy(update={'external_allowed':False}))
    with pytest.raises(ValueError,match='permission|source'):respond(f,p,g)

def test_owner_is_bound_to_host_context(tmp_path,monkeypatch):
    f,p,_=setup(tmp_path,monkeypatch)
    monkeypatch.setattr('app.research_lab.flow.getpass.getuser',lambda:'other-local-user')
    other=ResearchFlow(f.ws,ROUTE)
    with pytest.raises(PermissionError):other.read(p)

def test_changed_answer_invalidates_draft(tmp_path,monkeypatch):
    f,p,_=setup(tmp_path,monkeypatch)
    r=respond(f,p,grant(f,p));plan=f.prepare_plan(p,r['proposal_id'],expected_epoch=0)
    f.answer(p,'改看另一个目标',expected_epoch=0)
    with pytest.raises(ValueError,match='stale'):f.confirm_plan(p,plan['plan_hash'],expected_epoch=0)

def test_full_schema_and_method_catalog_in_input(tmp_path,monkeypatch):
    f,p,_=setup(tmp_path,monkeypatch)
    m=messages(f.packet(p));system=m[0]['content']
    assert '"additionalProperties": false' in system
    assert 'daily_volume_association_v1' in system and 'historical_prediction' in system
    assert 'input.parquet' not in json.dumps(m) and 'sha256' not in json.dumps(m)


def test_repeat_receipt_and_prepare_do_not_undo_confirmation(tmp_path,monkeypatch):
    f,p,_=setup(tmp_path,monkeypatch);g=grant(f,p);r=respond(f,p,g)
    plan=f.prepare_plan(p,r['proposal_id'],expected_epoch=0)
    approval=f.confirm_plan(p,plan['plan_hash'],expected_epoch=0)
    # Do not invoke the old grant after revision changed: it is stale by design.
    assert f.prepare_plan(p,r['proposal_id'],expected_epoch=0)['revision']==1
    assert f.read(p)['status']=='approved'
    handoff=f.execution_contract(p,approval['approval_id'])
    assert handoff['execution_started'] is False
    f.answer(p,'改变研究条件',expected_epoch=0)
    with pytest.raises(ValueError,match='stale'):f.execution_contract(p,approval['approval_id'])


def test_duplicate_model_receipt_reuses_proposal_before_plan(tmp_path,monkeypatch):
    f,p,_=setup(tmp_path,monkeypatch);g=grant(f,p)
    first=respond(f,p,g)
    second=f.request_understanding(p,g,'fixed',simulate=lambda *args:pytest.fail('successful receipt must be reused'))
    assert second['proposal_id']==first['proposal_id']
    assert f.read(p)['proposal_id']==first['proposal_id']


def test_cross_project_grant_never_dispatches(tmp_path,monkeypatch):
    f,p,_=setup(tmp_path,monkeypatch);g=grant(f,p)
    other=f.create('放量后收益如何','synthetic')
    with pytest.raises(ValueError,match='another project'):respond(f,other,g)
    assert f.access.ledger(g)==[]


def test_permission_change_after_prepare_blocks_confirmation(tmp_path,monkeypatch):
    f,p,d=setup(tmp_path,monkeypatch);r=respond(f,p,grant(f,p));plan=f.prepare_plan(p,r['proposal_id'],expected_epoch=0)
    f.register_dataset(d.model_copy(update={'external_allowed':False}))
    with pytest.raises(ValueError,match='source'):f.confirm_plan(p,plan['plan_hash'],expected_epoch=0)
