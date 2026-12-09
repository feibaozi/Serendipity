from datetime import date
import json
import sqlite3
import pyarrow as pa
import pyarrow.parquet as pq
import pytest
from app.platform_data.main_order_flow import prepare_main_order_flow_import, publish_main_order_flow_import, read_main_order_flow_day


@pytest.fixture
def source(tmp_path):
    root = tmp_path / 'source'
    identity = root / 'cn_governance/listing_identity/full/all.parquet'
    identity.parent.mkdir(parents=True)
    pq.write_table(pa.Table.from_pylist([dict(symbol='600519.XSHG', code6='600519', market='SH', listing_date=date(2001,8,27))]), identity)
    fields = []
    for prefix, label in [('main','主力'),('mega_order','超大单'),('large_order','大单')]:
        fields.extend([{'字段':f'today_{prefix}_net_inflow','说明':f'{label}净流入(万元)'}, {'字段':f'today_{prefix}_net_inflow_ratio','说明':f'{label}净流入占比(%，1表示1%)'}])
    (root/'数据字典.json').write_text(json.dumps({'数据集':[{'文件夹':'cn_mainflow_1d','表':[{'子文件夹':'full','字段':fields}]}]}),encoding='utf-8')
    write_rows(root,[flow()])
    return root


def flow(**overrides):
    return dict(dict(symbol='600519.XSHG',trade_date='2026-09-01',today_main_net_inflow=12.5,today_main_net_inflow_ratio=1.5,today_mega_order_net_inflow=20.,today_mega_order_net_inflow_ratio=None,today_large_order_net_inflow=-7.5,today_large_order_net_inflow_ratio=-0.5),**overrides)


def write_rows(root,rows):
    p=root/'cn_mainflow_1d/full/2026-09.parquet'
    p.parent.mkdir(parents=True,exist_ok=True)
    pq.write_table(pa.Table.from_pylist(rows),p)


def prepare(source,end='2026-09-03',symbols=None):
    return prepare_main_order_flow_import(source,symbols or ['600519.SH'],'2026-09-01',end)


def test_units_null_replay_revision_and_old_publication(source,tmp_path):
    db=tmp_path/'flow.sqlite'
    first=publish_main_order_flow_import(db,prepare(source))
    old=read_main_order_flow_day(db,first['publication_id'],'600519.SH','2026-09-01')
    assert old['main_net_amount']==125000
    assert old['large_net_amount']==-75000
    assert old['main_net_ratio']==1.5
    assert old['mega_net_ratio'] is None
    assert old['units']['main_net_amount']=='yuan'
    assert old['units']['main_net_ratio']=='percent'
    assert publish_main_order_flow_import(db,prepare(source))['changed_facts']==0
    write_rows(source,[flow(today_main_net_inflow=13.)])
    second=publish_main_order_flow_import(db,prepare(source))
    assert second['changed_facts']==1
    assert read_main_order_flow_day(db,first['publication_id'],'600519.XSHG','2026-09-01')['main_net_amount']==125000
    assert read_main_order_flow_day(db,second['publication_id'],'600519','2026-09-01')['main_net_amount']==130000
    with sqlite3.connect(db) as conn:
        assert conn.execute('select count(*) from main_order_flow_fact').fetchone()[0]==2


def test_duplicate_conflict_and_missing_volume_preserve_old(source,tmp_path):
    db=tmp_path/'flow.sqlite'
    first=publish_main_order_flow_import(db,prepare(source))
    write_rows(source,[flow(),flow()])
    prepared=prepare(source)
    assert prepared['manifest']['duplicate_rows']==1
    assert publish_main_order_flow_import(db,prepared)['changed_facts']==0
    write_rows(source,[flow(),flow(today_main_net_inflow=13.)])
    with pytest.raises(ValueError,match='Conflicting'):
        prepare(source)
    write_rows(source,[flow()])
    incomplete=prepare(source,'2026-10-01')
    assert incomplete['manifest']['missing_files']==['cn_mainflow_1d/full/2026-10.parquet']
    with pytest.raises(ValueError,match='Missing'):
        publish_main_order_flow_import(db,incomplete)
    assert read_main_order_flow_day(db,first['publication_id'],'600519.SH','2026-09-01')['main_net_amount']==125000


def test_unmatched_identity_is_recorded_and_cannot_publish(source,tmp_path):
    prepared=prepare(source,symbols=['600520.SH'])
    assert prepared['manifest']['unmatched_symbols']==['600520.SH']
    assert prepared['records']==[]
    with pytest.raises(ValueError,match='Unmatched'):
        publish_main_order_flow_import(tmp_path/'flow.sqlite',prepared)


def test_missing_observation_and_scope(source,tmp_path):
    db=tmp_path/'flow.sqlite';pub=publish_main_order_flow_import(db,prepare(source))['publication_id']
    assert read_main_order_flow_day(db,pub,'600519.SH','2026-09-02')['status']=='missing_observation'
    with pytest.raises(ValueError,match='Outside published'):
        read_main_order_flow_day(db,pub,'600519.SH','2026-08-31')
    with pytest.raises(ValueError,match='Unknown'):
        read_main_order_flow_day(db,99,'600519.SH','2026-09-01')


def test_source_read_stability_unit_change_nonfinite_and_write_guard(source,tmp_path,monkeypatch):
    prepared=prepare(source)
    with pytest.raises(ValueError,match='outside source root'):
        publish_main_order_flow_import(source/'bad.sqlite',prepared)
    write_rows(source,[flow(today_main_net_inflow=float('inf'))])
    with pytest.raises(ValueError,match='Nonfinite'):
        prepare(source)
    write_rows(source,[flow()])
    from app.platform_data import main_order_flow
    original=main_order_flow._read_partition
    def changing(path,columns,predicate=None):
        result=original(path,columns,predicate)
        if path.name=='2026-09.parquet':
            write_rows(source,[flow(today_main_net_inflow=14.)])
        return result
    monkeypatch.setattr(main_order_flow,'_read_partition',changing)
    with pytest.raises(ValueError,match='source changed'):
        prepare(source)
    monkeypatch.setattr(main_order_flow,'_read_partition',original)
    p=source/'数据字典.json';j=json.loads(p.read_text(encoding='utf-8'));j['数据集'][0]['表'][0]['字段'][0]['说明']='元'
    p.write_text(json.dumps(j),encoding='utf-8')
    with pytest.raises(ValueError,match='dictionary definitions changed'):
        prepare(source)
