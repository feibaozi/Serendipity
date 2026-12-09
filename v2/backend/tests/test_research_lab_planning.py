from pathlib import Path
import sqlite3
import pandas as pd
import pytest

from app.research_lab.planning import ResearchWorkspace, UnderstandingCard, DatasetCapability
from app.research_lab.execution import digest


def setup(root):
    root.mkdir(exist_ok=True)
    days=pd.bdate_range('2025-01-01',periods=45).strftime('%Y-%m-%d').tolist()
    f=root/'sample.parquet'
    pd.DataFrame([dict(stock_code='X',trade_date=d,volume=100.,close=10.,adj_factor=1.) for d in days]).to_parquet(f)
    data=DatasetCapability(dataset_id='fixture-v1', snapshot='sample.parquet', sha256=digest(f),
        symbols=['X'], calendar=days, available_time='unknown', volume_unit='lot', adjustment='close_times_factor')
    card=UnderstandingCard(original_text='成交量放大后收益如何？', question='放量与5日收益关联',
        purpose='association', symbols=['X'], signal='volume_ratio_20', outcome='adjusted_close_return_5',
        decision_time='after_close', research_mode='retrospective')
    return ResearchWorkspace(root),card,data


def test_fixed_receipt_plan_confirm_and_handoff_only(tmp_path,monkeypatch):
    ws,card,data=setup(tmp_path/'lab')
    monkeypatch.setattr('app.research_lab.execution.execute',lambda *a,**k:pytest.fail('no execution'))
    p=ws.create_project()
    revision=ws.propose(p,card,data,expected_revision=0)
    assert revision['capability']['status']=='exact'
    approved=ws.confirm(p,1,revision['plan_hash'],confirmed_by='user',accept_proxy=False)
    assert ws.confirm(p,1,revision['plan_hash'],confirmed_by='user',accept_proxy=False)==approved
    handoff=ws.execution_contract(p,approved['approval_id'])
    assert handoff['spec']['threshold']==2 and handoff['model_calls_allowed']==0
    assert handoff['entrypoint']=='app.research_lab.execution.execute'
    with sqlite3.connect(ws.db_path) as c:
        assert c.execute('SELECT count(*) FROM confirmations').fetchone()[0]==1


def test_unknown_availability_blocks_predictive_claim(tmp_path):
    ws,card,data=setup(tmp_path/'lab');p=ws.create_project()
    card=card.model_copy(update={'research_mode':'historical_prediction'})
    draft=ws.propose(p,card,data,expected_revision=0)
    assert draft['capability']['status']=='proxy'
    with pytest.raises(ValueError,match='proxy'):
        ws.confirm(p,1,draft['plan_hash'],confirmed_by='user',accept_proxy=False)
    approval=ws.confirm(p,1,draft['plan_hash'],confirmed_by='user',accept_proxy=True)
    assert ws.execution_contract(p,approval['approval_id'])['research_mode']=='retrospective'


def test_unanswered_and_unsupported_are_not_executable(tmp_path):
    ws,card,data=setup(tmp_path/'lab');p=ws.create_project()
    draft=ws.propose(p,card.model_copy(update={'signal':'auction_cancel','open_questions':['what is cancel?']}),data,expected_revision=0)
    assert draft['capability']['status']=='unsupported'
    with pytest.raises(ValueError,match='not executable'):
        ws.confirm(p,1,draft['plan_hash'],confirmed_by='user',accept_proxy=True)


def test_new_revision_requires_new_confirmation(tmp_path):
    ws,card,data=setup(tmp_path/'lab');p=ws.create_project()
    first=ws.propose(p,card,data,expected_revision=0)
    approval=ws.confirm(p,1,first['plan_hash'],confirmed_by='user')
    second=ws.propose(p,card.model_copy(update={'question':'新的解释口径'}),data,expected_revision=1)
    with pytest.raises(ValueError,match='stale'):
        ws.execution_contract(p,approval['approval_id'])
    with pytest.raises(ValueError,match='revision'):
        ws.propose(p,card,data,expected_revision=1)
    with pytest.raises(ValueError,match='hash'):
        ws.confirm(p,2,first['plan_hash'],confirmed_by='user')
    assert second['revision']==2


def test_snapshot_changed_after_confirmation_is_rejected(tmp_path):
    ws,card,data=setup(tmp_path/'lab');p=ws.create_project()
    draft=ws.propose(p,card,data,expected_revision=0)
    approval=ws.confirm(p,1,draft['plan_hash'],confirmed_by='user')
    (ws.root/'sample.parquet').write_bytes(b'changed')
    with pytest.raises(ValueError,match='integrity'):ws.execution_contract(p,approval['approval_id'])


def test_escape_and_no_research_permission(tmp_path):
    ws,card,data=setup(tmp_path/'lab');p=ws.create_project()
    with pytest.raises(ValueError,match='scope'):
        ws.propose(p,card,data.model_copy(update={'snapshot':'../sample.parquet'}),expected_revision=0)
    draft=ws.propose(p,card,data.model_copy(update={'research_allowed':False}),expected_revision=0)
    assert draft['capability']['status']=='unsupported'


def test_read_unknown_project_does_not_repair_or_insert(tmp_path):
    ws,_,_=setup(tmp_path/'lab')
    before=ws.db_path.read_bytes()
    with pytest.raises(KeyError):ws.read_project('unknown')
    assert ws.db_path.read_bytes()==before


def test_fixed_contract_rejects_extra_model_instructions():
    with pytest.raises(ValueError):UnderstandingCard(original_text='x',question='y',purpose='association',symbols=['X'],
        signal='volume_ratio_20',outcome='adjusted_close_return_5',decision_time='after_close',research_mode='retrospective',execute_sql='DELETE')


def test_no_confirmation_no_handoff_or_production_writes(tmp_path,monkeypatch):
    from app.db import connection
    monkeypatch.setattr(connection,'get_conn',lambda:pytest.fail('production DB forbidden'))
    monkeypatch.setattr(connection,'init_db',lambda:pytest.fail('production schema forbidden'))
    ws,card,data=setup(tmp_path/'lab');p=ws.create_project()
    ws.propose(p,card,data,expected_revision=0)
    with pytest.raises(ValueError,match='confirmation missing'):ws.execution_contract(p,'invented')
    assert ws.db_path.parent==tmp_path/'lab'


def test_missing_numeric_schema_cannot_be_attested_by_receipt(tmp_path):
    ws,card,data=setup(tmp_path/'lab');p=ws.create_project()
    path=ws.root/'sample.parquet'
    f=pd.read_parquet(path);f['volume']='not numeric';f.to_parquet(path)
    data=data.model_copy(update={'sha256':digest(path)})
    draft=ws.propose(p,card,data,expected_revision=0)
    assert 'nonnumeric_field:volume' in draft['capability']['blocking_reasons']


def test_original_text_is_not_replaced_by_model_rewrite(tmp_path):
    ws,card,data=setup(tmp_path/'lab');p=ws.create_project()
    ws.propose(p,card,data,expected_revision=0)
    with pytest.raises(ValueError,match='immutable'):
        ws.propose(p,card.model_copy(update={'original_text':'rewritten'}),data,expected_revision=1)
    assert ws.read_project(p)['revision']==1


def test_every_revision_must_have_its_own_user_confirmation(tmp_path):
    ws,card,data=setup(tmp_path/'lab');p=ws.create_project()
    draft=ws.propose(p,card,data,expected_revision=0)
    with pytest.raises(ValueError,match='confirmer'):
        ws.confirm(p,1,draft['plan_hash'],confirmed_by=' ')
    ws.propose(p,card,data,expected_revision=1)
    assert ws.read_project(p)['revision']==2
    with sqlite3.connect(ws.db_path) as conn:
        assert conn.execute('SELECT count(*) FROM confirmations').fetchone()[0]==0


def test_plan_survives_reopen_and_history_is_readonly(tmp_path):
    ws,card,data=setup(tmp_path/'lab');p=ws.create_project()
    first=ws.propose(p,card,data,expected_revision=0)
    second=ws.propose(p,card.model_copy(update={'question':'另一种解释'}),data,expected_revision=1)
    reopened=ResearchWorkspace(ws.root)
    before=ws.db_path.read_bytes()
    assert reopened.read_plan(p,1)==first
    assert reopened.read_plan(p)==second
    assert before==ws.db_path.read_bytes()
