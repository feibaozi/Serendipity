import json
import pytest

from app.db.connection import get_conn, init_db
from app.market_universe import choice_industry_membership as industry


def interval(identity, start, end, *, stock='000001', source='choice/sector', kind='industry'):
    return dict(interval_id=identity, sector_id='industry:004001', sector_type=kind,
                sector_code='004001', sector_name='Agriculture', stock_code=stock, stock_name='Example',
                in_date=start, out_date=end, is_current=int(end is None), source_id=source,
                source_run_id='original', fetched_at='2026-01-01', data_version='choice-industry-interval-v1',
                quality_status='verified', raw_json=json.dumps({'membership_level':'l1','parent_code':None}))


def seed(rows):
    with get_conn() as conn:
        for row in rows:
            columns=','.join(row)
            conn.execute(f'INSERT INTO sector_membership_interval_v2 ({columns}) VALUES ({",".join("?" for _ in row)})',list(row.values()))


def saved():
    with get_conn() as conn:
        return [dict(row) for row in conn.execute('SELECT * FROM sector_membership_interval_v2 ORDER BY interval_id')]


@pytest.fixture(autouse=True)
def initialized():
    init_db()


def approve(monkeypatch, rows):
    monkeypatch.setattr(industry,'audit_choice_historical_industry', lambda **_: {
        'status':'passed','strict_ready':True,'intervals':rows,
    })


def write_window():
    return industry.materialize_choice_historical_industry(start_date='2026-01-05',end_date='2026-01-05',
        stock_codes=['000001'],write=True,source_run_id='window-run')


def test_window_preserves_other_dates_stocks_sources_and_sector_types(monkeypatch):
    untouched=[interval('before','2026-01-02','2026-01-04'),interval('after','2026-01-06','2026-01-10'),
               interval('other-stock','2026-01-01',None,stock='000002'),
               interval('other-source','2026-01-01',None,source='other-source'),
               interval('other-type','2026-01-01',None,kind='concept')]
    seed(untouched+[interval('old-day','2026-01-05','2026-01-06')])
    approve(monkeypatch,[interval('new-day','2026-01-05','2026-01-06')])
    write_window()
    actual={row['interval_id']:row for row in saved()}
    assert 'old-day' not in actual
    assert 'new-day' in actual
    for row in untouched:
        assert actual[row['interval_id']]==row


@pytest.mark.parametrize('end',['2026-01-10',None])
def test_crossing_window_is_split_without_losing_old_evidence(monkeypatch,end):
    original=interval('span','2026-01-02',end)
    seed([original])
    approve(monkeypatch,[interval('new-day','2026-01-05','2026-01-06')])
    write_window()
    rows=saved()
    assert len(rows)==3
    fragments=[r for r in rows if r['interval_id']!='new-day']
    assert {(r['in_date'],r['out_date']) for r in fragments}=={('2026-01-02','2026-01-05'),('2026-01-06',end)}
    for row in fragments:
        assert row['raw_json']==original['raw_json']
        assert row['source_run_id']=='original'
        assert row['interval_id']==industry._interval_id(sector_code=row['sector_code'],stock_code=row['stock_code'],in_date=row['in_date'],out_date=row['out_date'])
    write_window()
    assert len(saved())==3


def test_new_negative_membership_replaces_only_validated_day(monkeypatch):
    seed([interval('span','2026-01-02','2026-01-10')])
    approve(monkeypatch,[])
    write_window()
    assert {(r['in_date'],r['out_date']) for r in saved()}=={('2026-01-02','2026-01-05'),('2026-01-06','2026-01-10')}


def test_interval_failure_rolls_back_window_deletion_and_fragments(monkeypatch):
    seed([interval('span','2026-01-02','2026-01-10')])
    before=saved()
    approve(monkeypatch,[interval('new-day','2026-01-05','2026-01-06')])
    with get_conn() as conn:
        conn.execute("CREATE TRIGGER fail_window BEFORE INSERT ON sector_membership_interval_v2 WHEN NEW.source_run_id='window-run' BEGIN SELECT RAISE(ABORT,'test failure'); END")
    with pytest.raises(Exception,match='test failure'):
        write_window()
    assert saved()==before


def test_blocked_or_dry_run_never_deletes_existing_intervals(monkeypatch):
    seed([interval('span','2026-01-02','2026-01-10')])
    before=saved()
    monkeypatch.setattr(industry,'audit_choice_historical_industry',lambda **_: {'status':'blocked','strict_ready':False})
    assert write_window()['writes_performed'] is False
    approve(monkeypatch,[interval('new-day','2026-01-05','2026-01-06')])
    assert industry.materialize_choice_historical_industry(start_date='2026-01-05',end_date='2026-01-05',write=False)['writes_performed'] is False
    assert saved()==before


def test_out_of_window_audit_output_is_rejected_before_mutation(monkeypatch):
    seed([interval('span','2026-01-02','2026-01-10')])
    before=saved()
    approve(monkeypatch,[interval('bad','2026-01-02','2026-01-06')])
    with pytest.raises(ValueError,match='interval_outside_materialization_window'):
        write_window()
    assert saved()==before


def test_full_range_requires_population_observations_on_each_open_date(monkeypatch):
    from test_choice_industry_membership import _catalog,_members,_observations
    monkeypatch.setattr(industry,'get_open_trade_dates',lambda *args,**kwargs:['2026-01-02','2026-01-05'])
    monkeypatch.setattr(industry,'_load_choice_rows',lambda **_: (_observations(['2026-01-02','2026-01-05']),_members(['2026-01-02','2026-01-05']),{}))
    monkeypatch.setattr(industry,'load_choice_sector_catalog',_catalog)
    monkeypatch.setattr(industry,'_load_active_stock_dates',lambda **_: {'000001':{'2026-01-02'}})
    report=industry.audit_choice_historical_industry(start_date='2026-01-02',end_date='2026-01-05')
    assert report['strict_ready'] is False
    assert report['missing_population_dates']==['2026-01-05']
