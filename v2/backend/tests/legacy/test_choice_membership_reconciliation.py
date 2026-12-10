import json

import pytest

from app.db.connection import get_conn, init_db
from app.market_universe import choice_sector_import as importer


DAY = '2026-10-26'
CODE = '301569'


@pytest.fixture
def source():
    init_db()
    records = [
        {'board_code':'004018','board_name':'Medicine','kind':'industry_l1'},
        {'board_code':'004018001','board_name':'Chemicals','kind':'industry_l2','parent_code':'004018'},
        {'board_code':'004018001001','board_name':'Ingredients','kind':'industry_l3','parent_code':'004018001'},
        {'board_code':'007001','board_name':'Concept','kind':'concept_or_style'},
    ]
    facts=[importer.build_choice_sector_facts(r,trade_date=DAY,
        raw_members=[CODE+'.SZ','New issuer'],stock_master={}) for r in records]
    importer.persist_choice_sector_facts(facts,write=True,source_run_id='source-before-master')
    return records


def history(*, day=DAY, status='verified', list_date='2026-10-15', delist_date=None):
    with get_conn() as c:
        c.execute('''INSERT INTO stock_master_history_v2
            (stock_code,entity_id,as_of_date,canonical_name,list_status,list_date,delist_date,
             quality_status,source_id,fetched_at,data_version)
            VALUES (?,?,?,'New issuer','L',?,?,?,'test','2026-10-27','test')''',
            (CODE,'stock:'+CODE+'.SZ',day,list_date,delist_date,status))


def rows(table):
    with get_conn() as c:
        return [tuple(r) for r in c.execute(f'SELECT * FROM {table} ORDER BY rowid')]


def test_reconcile_exact_observation_after_verified_identity_arrives(source):
    before=rows('choice_sector_observation_v2')
    assert not rows('choice_sector_membership_v2')
    history()
    preview=importer.reconcile_choice_sector_memberships(as_of_date=DAY,write=False)
    assert preview['resolved_count']==4
    assert not rows('choice_sector_membership_v2')
    result=importer.reconcile_choice_sector_memberships(as_of_date=DAY,write=True)
    assert result['inserted_count']==4
    with get_conn() as c:
        members=[dict(r) for r in c.execute('SELECT * FROM choice_sector_membership_v2')]
    assert all(r['stock_code']==CODE and r['is_member']==1 and r['quality_status']=='verified' for r in members)
    assert all(json.loads(r['raw_json'])['source_observation_id'] for r in members)
    assert all(r['source_id']=='choice/sector' for r in members)
    assert rows('choice_sector_observation_v2')==before
    unchanged=rows('choice_sector_membership_v2')
    assert importer.reconcile_choice_sector_memberships(as_of_date=DAY,write=True)['inserted_count']==0
    assert rows('choice_sector_membership_v2')==unchanged


@pytest.mark.parametrize('kwargs', [
    {'day':'2026-10-23'}, {'status':'partial'}, {'list_date':'2026-10-27'}, {'delist_date':DAY},
])
def test_reconcile_requires_same_day_listed_verified_identity(source,kwargs):
    history(**kwargs)
    assert importer.reconcile_choice_sector_memberships(as_of_date=DAY,write=True)['inserted_count']==0
    assert not rows('choice_sector_membership_v2')


def test_reconcile_never_infers_from_neighbors_or_bad_observations(source):
    history()
    with get_conn() as c:
        c.execute("UPDATE choice_sector_observation_v2 SET source_status='source_failed'")
    assert importer.reconcile_choice_sector_memberships(as_of_date=DAY,write=True)['inserted_count']==0
    with get_conn() as c:
        c.execute("UPDATE choice_sector_observation_v2 SET source_status='ok',is_accounted=0")
    assert importer.reconcile_choice_sector_memberships(as_of_date=DAY,write=True)['inserted_count']==0
    with get_conn() as c:
        c.execute("UPDATE choice_sector_observation_v2 SET is_accounted=1,unmatched_codes_json='[]'")
    assert importer.reconcile_choice_sector_memberships(as_of_date=DAY,write=True)['inserted_count']==0


def test_reconcile_does_not_overwrite_negative_fact_or_mutate_other_day(source):
    history()
    with get_conn() as c:
        c.execute('''INSERT INTO choice_sector_membership_v2
            (sector_id,sector_type,sector_code,stock_code,as_of_date,is_member,source_id,
             fetched_at,data_version,quality_status,raw_json)
            VALUES ('choice:industry:004018','industry','004018',?,?,0,'choice/sector',
             '2026-10-27','test','verified','{"explicit_negative":true}')''',(CODE,DAY))
    old=rows('choice_sector_membership_v2')[0]
    result=importer.reconcile_choice_sector_memberships(as_of_date=DAY,write=True)
    assert result['inserted_count']==3
    assert rows('choice_sector_membership_v2')[0]==old
    assert importer.reconcile_choice_sector_memberships(as_of_date='2026-10-23',write=True)['inserted_count']==0


def test_reconcile_rolls_back_all_new_members_if_write_fails(source):
    history()
    with get_conn() as c:
        c.execute('''CREATE TRIGGER fail_reconcile BEFORE INSERT ON choice_sector_membership_v2
            WHEN NEW.sector_code='004018001' BEGIN SELECT RAISE(ABORT,'fail test'); END''')
    with pytest.raises(Exception,match='fail test'):
        importer.reconcile_choice_sector_memberships(as_of_date=DAY,write=True)
    assert not rows('choice_sector_membership_v2')


def test_daily_canonical_reconciles_before_metrics_and_industry(source,monkeypatch):
    from app.market_universe import choice_sector_canonical_daily_update as daily
    history()
    monkeypatch.setattr(daily,'get_open_trade_dates',lambda *a,**k:[DAY])
    monkeypatch.setattr(daily,'get_choice_sector_coverage',lambda **k:{
        'expected_sector_count':4,'covered_sector_count':4,'missing_sector_count':0,
        'observation_by_type':{'all':{'usable_member_observed_count':4}}})
    def audit(**kwargs):
        assert len(rows('choice_sector_membership_v2'))==4
        return {'days':[{'stock_complete_sector_count':4}]}
    monkeypatch.setattr(daily,'audit_sector_daily_recovery',audit)
    monkeypatch.setattr(daily,'materialize_sector_daily_canonical',lambda **k:audit())
    monkeypatch.setattr(daily,'materialize_choice_historical_industry',lambda **k:{'strict_ready':True})
    result=daily.run_choice_sector_canonical_daily_update(as_of_date=DAY,write=True)
    assert result['status']=='succeeded'
    assert result['membership_reconciliation']['inserted_count']==4


def test_reconcile_invalidates_only_affected_day_choice_metric_cache(source):
    history()
    def metric(code,day,provider):
        with get_conn() as c:
            c.execute('''INSERT INTO sector_daily_canonical_v2
                (trade_date,sector_id,sector_type,sector_code,sector_name,member_source_id,
                 membership_as_of_date,stock_daily_source_id,calculation_method,calculated_at)
                VALUES (?,?,'industry',?,'Old metric',?,?,'test','test','2026-10-27')''',
                (day,'industry:'+code,code,provider,day))
    metric('004018',DAY,'choice/sector')
    metric('004018','2026-10-23','choice/sector')
    metric('007999',DAY,'choice/sector')
    metric('004018001',DAY,'other/provider')
    before=rows('sector_daily_canonical_v2')
    importer.reconcile_choice_sector_memberships(as_of_date=DAY,write=False)
    assert rows('sector_daily_canonical_v2')==before
    result=importer.reconcile_choice_sector_memberships(as_of_date=DAY,write=True)
    with get_conn() as c:
        assert c.execute('SELECT COUNT(*) FROM sector_daily_canonical_v2').fetchone()[0]==3
        assert c.execute('SELECT COUNT(*) FROM sector_daily_canonical_v2 WHERE trade_date=? AND sector_code=?',
            (DAY,'004018')).fetchone()[0]==0
    assert result['invalidated_metric_count']==1


def test_reconciled_only_members_cannot_be_misreported_as_empty_or_ready(source,monkeypatch):
    from app.market_universe import choice_sector_canonical_daily_update as daily
    history()
    monkeypatch.setattr(daily,'get_open_trade_dates',lambda *a,**k:[DAY])
    monkeypatch.setattr(daily,'get_choice_sector_coverage',lambda **k:{
        'expected_sector_count':4,'covered_sector_count':4,'missing_sector_count':0,
        'observation_by_type':{'all':{'usable_member_observed_count':0}}})
    counts={'member_evidence_sector_count':4,'stock_complete_sector_count':0}
    monkeypatch.setattr(daily,'audit_sector_daily_recovery',lambda **k:{'days':[counts]})
    monkeypatch.setattr(daily,'materialize_sector_daily_canonical',lambda **k:{'days':[counts]})
    monkeypatch.setattr(daily,'materialize_choice_historical_industry',lambda **k:{'strict_ready':True})
    for _ in range(2):
        result=daily.run_choice_sector_canonical_daily_update(as_of_date=DAY,write=True)
        assert result['status']=='blocked'
        assert result['summary']['member_board_count']==4
