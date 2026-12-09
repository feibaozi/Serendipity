from functools import partial
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from app.evidence.facts import get_fact_evidence
from app.platform_data.main_order_flow import publish_main_order_flow_import, read_main_order_flow_day
from test_fact_evidence import _setup_db
from test_platform_main_order_flow import source, prepare, flow, write_rows


def test_published_flow_is_independent_and_fixed(source,tmp_path,monkeypatch):
    _setup_db(tmp_path,monkeypatch)
    path=tmp_path/'published.sqlite'
    first=publish_main_order_flow_import(path,prepare(source))
    reader=partial(read_main_order_flow_day,path,first['publication_id'])
    baseline=get_fact_evidence('2026-09-01','600519.SH')
    assert 'main_order_flow' not in baseline['facts']
    write_rows(source,[flow(today_main_net_inflow=15.)])
    second=publish_main_order_flow_import(path,prepare(source))
    result=get_fact_evidence('20260901','600519.SH',published_main_order_flow_reader=reader)
    layer=result['facts']['main_order_flow']
    assert layer['label']=='主力及大单净流入'
    assert layer['status']=='partial' and layer['missing_fields']==['mega_net_ratio']
    assert layer['publication_id']==first['publication_id']
    assert layer['units']['main_net_amount']=='yuan'
    assert layer['units']['main_net_ratio']=='percent'
    assert layer['time_mode']=='current_revision_for_retrospective_use'
    assert layer['limitations']
    assert layer['rows'][0]['main_net_amount']==125000
    assert layer['rows'][0]['large_net_amount']==-75000
    assert layer['rows'][0]['mega_net_ratio'] is None
    assert result['facts']['capital_flow']==baseline['facts']['capital_flow']
    newer=get_fact_evidence('2026-09-01','600519.SH',published_main_order_flow_reader=partial(read_main_order_flow_day,path,second['publication_id']))
    assert newer['facts']['main_order_flow']['rows'][0]['main_net_amount']==150000
    missing=get_fact_evidence('2026-09-02','600519.SH',published_main_order_flow_reader=reader)['facts']['main_order_flow']
    assert missing['status']=='missing' and missing['rows']==[]


def test_flow_requires_explicit_security_day():
    def reader(symbol,day):
        pytest.fail('Selection cannot be inferred')
    with pytest.raises(ValueError,match='explicit stock code and trade date'):
        get_fact_evidence('2026-09-01',published_main_order_flow_reader=reader)
    with pytest.raises(ValueError,match='explicit stock code and trade date'):
        get_fact_evidence(stock_code='600519.SH',published_main_order_flow_reader=reader)


@pytest.mark.parametrize('field,unit',[('main_net_amount','ten_thousand_yuan'),('mega_net_amount','USD'),('large_net_ratio','fraction')])
def test_flow_rejects_wrong_units(source,tmp_path,monkeypatch,field,unit):
    _setup_db(tmp_path,monkeypatch)
    path=tmp_path/'published.sqlite';pub=publish_main_order_flow_import(path,prepare(source))
    def reader(symbol,day):
        row=read_main_order_flow_day(path,pub['publication_id'],symbol,day)
        row['units'][field]=unit
        return row
    with pytest.raises(ValueError,match='unit'):
        get_fact_evidence('2026-09-01','600519.SH',published_main_order_flow_reader=reader)


def test_normal_http_flow_injection(source,tmp_path,monkeypatch):
    from app.api import evidence
    _setup_db(tmp_path,monkeypatch)
    path=tmp_path/'published.sqlite';pub=publish_main_order_flow_import(path,prepare(source))
    reader=partial(read_main_order_flow_day,path,pub['publication_id'])
    app=FastAPI();app.include_router(evidence.router,prefix='/api/v2')
    assert evidence.fact_main_order_flow_reader() is None
    app.dependency_overrides[evidence.fact_main_order_flow_reader]=lambda:reader
    response=TestClient(app).get('/api/v2/evidence/facts',params={'trade_date':'2026-09-01','stock_code':'600519.SH'})
    assert response.status_code==200 and response.json()['ok'] is True
    layer=response.json()['data']['facts']['main_order_flow']
    assert layer['publication_id']==pub['publication_id']
    assert layer['rows'][0]['main_net_amount']==125000
    assert 'net_mf_amount' not in layer['rows'][0]
