import copy
import sqlite3

import pytest

from app.platform_data.board_import import publish_board_import, read_board_day


@pytest.fixture
def prepared():
    return {'manifest': {'system':'eastmoney','boards':['BK0145.DC'],'start':'2026-11-04',
        'end':'2026-11-04','files':[],'limitations':['Observed members only']},
        'data': {'dc_index':[dict(ts_code='BK0145.DC',trade_date='2026-11-04',name='上海',idx_type='地域',pct_change=-1.46)],
        'dc_daily':[dict(ts_code='BK0145.DC',trade_date='2026-11-04',close=100.,pct_change=3.21)],
        'dc_member':[dict(ts_code='BK0145.DC',trade_date='2026-11-04',con_code='600519.SH')]*2}}


def read(path, version):
    return read_board_day(path,version,'BK0145.DC','2026-11-04')


def test_independent_pct_and_member_dedup(tmp_path,prepared):
    p=tmp_path/'board.sqlite'
    first=publish_board_import(p,prepared)
    result=read(p,first['publication_id'])
    assert result['directory']['directory_pct']==-1.46
    assert result['price']['price_pct']==3.21
    assert result['members']==['600519.SH']
    assert result['member_status']=='observed_incomplete'
    assert publish_board_import(p,prepared)['reused']


def test_missing_members_remain_unknown(tmp_path,prepared):
    prepared['data']['dc_member']=[]
    p=tmp_path/'board.sqlite'
    first=publish_board_import(p,prepared)
    assert read(p,first['publication_id'])['member_status']=='unknown'
    assert read(p,first['publication_id'])['price'] is not None


def test_unchanged_manifest_and_real_revision(tmp_path,prepared):
    p=tmp_path/'board.sqlite'
    first=publish_board_import(p,prepared)
    prepared['manifest']['files']=['changed-container']
    publish_board_import(p,prepared)
    with sqlite3.connect(p) as conn:
        assert conn.execute('SELECT COUNT(*) FROM board_price').fetchone()[0]==1
    prepared['data']['dc_daily'][0]['pct_change']=4.
    second=publish_board_import(p,prepared)
    assert read(p,first['publication_id'])['price']['price_pct']==3.21
    assert read(p,second['publication_id'])['price']['price_pct']==4.


def test_same_name_in_different_system_stays_separate(tmp_path,prepared):
    p=tmp_path/'board.sqlite'
    first=publish_board_import(p,prepared)
    other=copy.deepcopy(prepared)
    other['manifest']['system']='another-classification'
    other['data']['dc_daily'][0]['pct_change']=9.
    second=publish_board_import(p,other)
    assert read(p,first['publication_id'])['price']['price_pct']==3.21
    assert read(p,second['publication_id'])['price']['price_pct']==9.


def test_later_missing_member_scope_does_not_claim_old_members(tmp_path, prepared):
    path = tmp_path / 'board.sqlite'
    first = publish_board_import(path, prepared)
    prepared['data']['dc_member'] = []
    latest = publish_board_import(path, prepared)
    assert read(path, first['publication_id'])['members'] == ['600519.SH']
    current = read(path, latest['publication_id'])
    assert current['members'] == []
    assert current['member_status'] == 'unknown'
