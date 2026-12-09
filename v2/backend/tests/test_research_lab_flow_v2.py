import json
import pandas as pd
import pytest
from app.research_lab.planning import ResearchWorkspace,DatasetCapability
from app.research_lab.execution import digest
from app.research_lab.flow_v2 import ResearchFlowV2
from app.research_lab.understanding_v2_channel import PROTOCOL, messages
from test_research_lab_understanding_v2 import fixture

ROUTE=dict(model='deepseek-flash',endpoint='https://api.deepseek.com/v1',max_output=4096,input_price='1',output_price='3',extra_params={})

def setup(tmp_path,monkeypatch):
    monkeypatch.setattr('app.research_lab.flow.getpass.getuser',lambda:'fixture-owner')
    p,c,d=fixture();ws=ResearchWorkspace(tmp_path/'lab')
    pd.DataFrame([dict(stock_code='X',trade_date=day,volume=100.,close=10.,adj_factor=1.) for day in d['calendar']]).to_parquet(ws.root/'synthetic.parquet')
    source=DatasetCapability(dataset_id=d['dataset_id'],snapshot='synthetic.parquet',sha256=digest(ws.root/'synthetic.parquet'),
        symbols=d['symbols'],calendar=d['calendar'],available_time='unknown',volume_unit='lot',adjustment='close_times_factor',external_allowed=True)
    f=ResearchFlowV2(ws,ROUTE);f.register_dataset(source);f.register_data_facts(d)
    project=f.create(p['original_text'],source.dataset_id)
    return f,project,p,d

def ask(f,project,proposal,key='one'):
    g=f.authorize_understanding(project,expected_epoch=f.read(project)['epoch'],max_tokens=50000,max_cost_micros=1000000,output_tokens=2000)
    r=f.request_understanding(project,g,key,simulate=lambda *a:dict(content=json.dumps(proposal),finish_reason='stop',model='fixture',usage={'prompt_tokens':100,'completion_tokens':50}))
    return g,r


def test_v2_same_answer_reaches_compiler_but_never_auto_approval(tmp_path,monkeypatch):
    f,project,p,d=setup(tmp_path,monkeypatch)
    monkeypatch.setattr('app.research_lab.execution.execute',lambda *a,**kw:pytest.fail('no execution'))
    g,r=ask(f,project,p)
    assert r['status']=='returned' and f.read(project)['status']=='proposal_ready'
    plan=f.prepare_plan(project,r['proposal_id'],expected_epoch=0)
    assert plan['status']=='ready_for_confirmation' and not plan['approved']
    assert f.prepare_plan(project,r['proposal_id'],expected_epoch=0)==plan
    approval=f.confirm_plan(project,plan['plan_hash'],expected_epoch=0)
    assert not approval['execution_started']
    with f.ws.connection(readonly=True) as conn:
        assert conn.execute('SELECT count(*) FROM confirmations').fetchone()[0]==0
        assert conn.execute('SELECT count(*) FROM revisions').fetchone()[0]==0
        assert conn.execute('SELECT count(*) FROM flow_v2_approvals').fetchone()[0]==1
        assert conn.execute('SELECT count(*) FROM flow_v2_starts').fetchone()[0]==0


def test_same_call_schema_prompt_and_contract_namespace(tmp_path,monkeypatch):
    f,project,p,d=setup(tmp_path,monkeypatch)
    system=messages(f.packet(project))[0]['content']
    assert '"understanding_v2"' in system and 'daily_volume_association_v1' in system
    assert 'input.parquet' not in system
    g,r=ask(f,project,p)
    with f.ws.connection(readonly=True) as conn:
        grant=json.loads(conn.execute('SELECT document FROM model_grants WHERE grant_id=?',(g,)).fetchone()[0])
    assert grant['protocol_id']=='understanding_v2' and grant['prompt_hash']


def test_targeted_answer_recompiles_and_closes_question(tmp_path,monkeypatch):
    f,project,p,d=setup(tmp_path,monkeypatch)
    defined=p['signal'];p['signal']=dict(origin='unresolved',value=None,evidence=[])
    g,r=ask(f,project,p)
    assert f.prepare_plan(project,r['proposal_id'],expected_epoch=0)['status']=='needs_clarification'
    text='Use previous 20 sessions excluding today, at least 2x mean.'
    f.answer(project,text,expected_epoch=0,targets=['signal'])
    p['signal']=defined;p['signal']['evidence']=[dict(turn_id='t1',quote=text)]
    p['issues']=[]  # A current issue is unresolved, not a historical question to close.
    g,r=ask(f,project,p,key='second')
    plan=f.prepare_plan(project,r['proposal_id'],expected_epoch=1)
    assert plan['status']=='ready_for_confirmation' and plan['questions']==[]


def test_false_source_is_rejected_and_usage_kept(tmp_path,monkeypatch):
    f,project,p,d=setup(tmp_path,monkeypatch)
    p['signal']['evidence'][0]['quote']='made up'
    g,r=ask(f,project,p)
    assert r['status']=='rejected' and r['cost_micros']==250
    assert f.read(project)['proposal_id'] is None


def test_trusted_data_revision_invalidates_grant_and_plan(tmp_path,monkeypatch):
    f,project,p,d=setup(tmp_path,monkeypatch);g,r=ask(f,project,p)
    plan=f.prepare_plan(project,r['proposal_id'],expected_epoch=0)
    d['quality_ready']=None;d['version']='two';f.register_data_facts(d)
    with pytest.raises(ValueError,match='capability'):f.request_understanding(project,g,'new',simulate=lambda *a:pytest.fail('not sent'))
    with pytest.raises(ValueError,match='capability'):f.prepare_plan(project,r['proposal_id'],expected_epoch=0)


def test_v1_response_not_converted_to_v2(tmp_path,monkeypatch):
    f,project,p,d=setup(tmp_path,monkeypatch)
    _,r=ask(f,project,dict(original_text=p['original_text'],question='v1 shape'))
    assert r['status']=='rejected'


def test_packet_does_not_expose_data_facts_as_model_authority(tmp_path,monkeypatch):
    f,project,p,d=setup(tmp_path,monkeypatch);packet=f.packet(project)
    assert 'quality_ready' not in json.dumps(packet) and 'synthetic.parquet' not in json.dumps(packet)
    assert 'required_turns' in packet['context']
    with pytest.raises(TypeError):f.register_data_facts(d,approved_by='model')


def test_successful_receipt_is_reused_without_second_response(tmp_path,monkeypatch):
    f,project,p,d=setup(tmp_path,monkeypatch);g,r=ask(f,project,p)
    again=f.request_understanding(project,g,'one',simulate=lambda *a:pytest.fail('no duplicate'))
    assert again['proposal_id']==r['proposal_id']
    assert len(f.access.ledger(g))==1


def test_unsupported_definition_and_quality_pending_never_become_ready(tmp_path,monkeypatch):
    f,project,p,d=setup(tmp_path,monkeypatch)
    p['signal']['value']['threshold']=3.0
    _,r=ask(f,project,p)
    assert f.prepare_plan(project,r['proposal_id'],expected_epoch=0)['status']=='unsupported'
    f,project,p,d=setup(tmp_path/'second',monkeypatch);d['quality_ready']=None;f.register_data_facts(d)
    _,r=ask(f,project,p)
    assert f.prepare_plan(project,r['proposal_id'],expected_epoch=0)['status']=='data_not_ready'


def test_stale_reply_or_unauthorized_target_cannot_override_latest_context(tmp_path,monkeypatch):
    f,project,p,d=setup(tmp_path,monkeypatch);g,r=ask(f,project,p)
    with pytest.raises(ValueError,match='targets'):f.answer(project,'new',expected_epoch=0,targets=['data.quality'])
    text='Change threshold to 3x.'
    f.answer(project,text,expected_epoch=0,targets=['signal'])
    with pytest.raises(ValueError,match='stale'):f.request_understanding(project,g,'one',simulate=lambda *a:pytest.fail('stale'))
    _,r=ask(f,project,p,key='stale-evidence')
    assert f.prepare_plan(project,r['proposal_id'],expected_epoch=1)['status']=='needs_clarification'


def test_v2_channel_uses_single_existing_transport_with_v2_messages(tmp_path,monkeypatch):
    import sys
    from contextlib import contextmanager
    from types import SimpleNamespace
    from app.research_lab import model_channel
    from app.news_policy import model_transport
    f,project,p,d=setup(tmp_path,monkeypatch);calls=[]
    @contextmanager
    def lease(**kwargs):yield '0'
    class Client:
        def __init__(self,**kwargs):
            assert kwargs['max_retries']==0
            self.chat=SimpleNamespace(completions=SimpleNamespace(with_raw_response=SimpleNamespace(create=self.create)))
        def __enter__(self):return self
        def __exit__(self,*args):pass
        def create(self,**kwargs):
            calls.append(kwargs)
            response=SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content=json.dumps(p)),finish_reason='stop')],model='fixture',usage=None)
            return SimpleNamespace(parse=lambda:response,status_code=200)
    route=dict(ROUTE,key_env='DEEPSEEK_API_KEY')
    monkeypatch.setitem(sys.modules,'openai',SimpleNamespace(OpenAI=Client))
    monkeypatch.setattr(model_channel,'configured_route',lambda:route)
    monkeypatch.setattr(model_channel,'available_account',lambda key:True)
    monkeypatch.setattr(model_transport,'settings',lambda:{'DEEPSEEK_API_KEY':'dummy'})
    monkeypatch.setattr(model_transport,'account_pool',lambda *a:SimpleNamespace(lease=lease))
    receipt=PROTOCOL.send(route,f.packet(project),route['max_output'],before_send=lambda:None)
    assert len(calls)==1 and 'OUTPUT_SCHEMA' in calls[0]['messages'][0]['content']
    assert '"understanding_v2"' in calls[0]['messages'][0]['content']
    assert PROTOCOL.parse_response(receipt['content'],f.packet(project))['schema_version']=='understanding_v2'
