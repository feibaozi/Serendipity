from datetime import date
import sqlite3

import pyarrow as pa
import pyarrow.parquet as pq
import pytest

from app.platform_data.reference_import import prepare_reference_import, publish_reference_import, read_reference_day


@pytest.fixture
def source(tmp_path):
    root = tmp_path / 'source'
    def write(relative, rows):
        path = root / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        pq.write_table(pa.Table.from_pylist(rows), path)
    write('cn_governance/listing_identity/full/all.parquet',
          [dict(symbol='600519.XSHG', code6='600519', market='SH')])
    write('cn_valuation_1d/full/2026-09.parquet',
          [dict(symbol='600519.XSHG', trade_date='2026-09-01', circulating_shares=1000.)])
    write('trade_calendar/full/all.parquet',
          [dict(exchange='SSE', cal_date=date(2026, 9, 1), is_open=1, confirmed=True),
           dict(exchange='SSE', cal_date=date(2026, 9, 2), is_open=1, confirmed=False)])
    write('cn_adj_factor/full/all.parquet',
          [dict(symbol='600519.XSHG', d=date(1900, 1, 1), hfq_factor=1.),
           dict(symbol='600519.XSHG', d=date(2026, 8, 1), hfq_factor=2.)])
    write('cn_suspend/full/all.parquet',
          [dict(ts_code='600519.SH', suspend_date=date(2026, 9, 1), resume_date=date(2026, 9, 2), source='tushare')])
    return root


def prepare(source):
    return prepare_reference_import(source, ['600519.SH'], '2026-09-01', '2026-09-03')


def test_day_query_preserves_effective_factor_and_interval_boundary(source, tmp_path):
    prepared = prepare(source)
    path = tmp_path / 'reference.sqlite'
    first = publish_reference_import(path, prepared)
    assert publish_reference_import(path, prepared)['reused']
    day = read_reference_day(path, first['publication_id'], '600519.SH', '2026-09-01')
    assert day['circulating_shares'] == 1000
    assert day['calendar'] == dict(is_open=1, confirmed=True)
    assert day['factor'] == dict(effective_day='2026-08-01', value=2)
    assert day['suspension_status'] == 'observed_suspended'
    resume = read_reference_day(path, first['publication_id'], '600519.SH', '2026-09-02')
    assert resume['suspension_status'] == 'no_matching_record'
    assert resume['circulating_shares'] is None
    assert resume['calendar']['confirmed'] is False


def test_closed_before_window_revision_replaces_old_open_interval(source, tmp_path):
    from datetime import date
    suspension = source / 'cn_suspend/full/all.parquet'
    original = dict(ts_code='600519.SH', suspend_date=date(2026, 8, 1),
                    resume_date=None, source='tushare')
    pq.write_table(pa.Table.from_pylist([original]), suspension)
    path = tmp_path / 'reference.sqlite'
    first = publish_reference_import(path, prepare(source))
    pq.write_table(pa.Table.from_pylist([{**original, 'resume_date': date(2026, 8, 31)}]), suspension)
    second = publish_reference_import(path, prepare(source))
    assert read_reference_day(path, first['publication_id'], '600519.SH', '2026-09-01')['suspension_status'] == 'observed_suspended'
    assert read_reference_day(path, second['publication_id'], '600519.SH', '2026-09-01')['suspension_status'] == 'no_matching_record'


def test_missing_factor_never_fills_one(source, tmp_path):
    (source / 'cn_adj_factor/full/all.parquet').unlink()
    path = tmp_path / 'reference.sqlite'
    first = publish_reference_import(path, prepare(source))
    row = read_reference_day(path, first['publication_id'], '600519.SH', '2026-09-01')
    assert row['factor'] is None
    assert 'cn_adj_factor/full/all.parquet' in row['missing_files']


def test_conflicting_key_rejected_before_publication(source):
    path = source / 'cn_valuation_1d/full/2026-09.parquet'
    pq.write_table(pa.Table.from_pylist([
        dict(symbol='600519.XSHG', trade_date='2026-09-01', circulating_shares=1000.),
        dict(symbol='600519.XSHG', trade_date='2026-09-01', circulating_shares=2000.)]), path)
    with pytest.raises(ValueError, match='Conflicting reference'):
        prepare(source)


def test_revision_retains_old_scope_and_unknown_day(source, tmp_path):
    prepared = prepare(source)
    path = tmp_path / 'reference.sqlite'
    first = publish_reference_import(path, prepared)
    prepared['data']['shares'] = [('600519.XSHG', '2026-09-01', 2000.)]
    second = publish_reference_import(path, prepared)
    assert second['publication_id'] != first['publication_id']
    assert read_reference_day(path, first['publication_id'], '600519.SH', '2026-09-01')['circulating_shares'] == 1000
    assert read_reference_day(path, second['publication_id'], '600519.SH', '2026-09-03')['calendar'] is None
    with pytest.raises(ValueError, match='Outside'):
        read_reference_day(path, first['publication_id'], '600519.SH', '2026-08-31')


def test_failed_publish_rolls_back_all_reference_rows(source, tmp_path):
    path = tmp_path / 'reference.sqlite'
    prepared = prepare(source)
    publish_reference_import(path, prepared)
    with sqlite3.connect(path) as conn:
        conn.execute("CREATE TRIGGER fail_share BEFORE INSERT ON reference_shares BEGIN SELECT RAISE(ABORT,'failure'); END")
    prepared['data']['shares'] = [('600519.XSHG', '2026-09-01', 2000.)]
    with pytest.raises(sqlite3.IntegrityError):
        publish_reference_import(path, prepared)
    with sqlite3.connect(path) as conn:
        assert conn.execute('SELECT COUNT(*) FROM reference_publication').fetchone()[0] == 1


def test_changed_manifest_does_not_duplicate_unchanged_facts(source, tmp_path):
    path = tmp_path / 'reference.sqlite'
    prepared = prepare(source)
    first = publish_reference_import(path, prepared)
    with sqlite3.connect(path) as conn:
        before = {name: conn.execute(f'SELECT COUNT(*) FROM reference_{name}').fetchone()[0]
                  for name in ('shares', 'calendar', 'factor', 'suspension')}
    prepared['manifest']['files'][0]['sha256'] = 'new-container-same-facts'
    second = publish_reference_import(path, prepared)
    assert second['publication_id'] != first['publication_id']
    with sqlite3.connect(path) as conn:
        after = {name: conn.execute(f'SELECT COUNT(*) FROM reference_{name}').fetchone()[0]
                 for name in before}
    assert after == before
    assert read_reference_day(path, second['publication_id'], '600519.SH', '2026-09-01')['circulating_shares'] == 1000


def test_single_fact_revision_adds_one_row_and_closes_suspension(source, tmp_path):
    path = tmp_path / 'reference.sqlite'
    prepared = prepare(source)
    first = publish_reference_import(path, prepared)
    prepared['data']['suspensions'] = [('600519.XSHG', '2026-09-01', '2026-09-03', 'tushare')]
    second = publish_reference_import(path, prepared)
    with sqlite3.connect(path) as conn:
        changed = sum(conn.execute(f'SELECT COUNT(*) FROM reference_{name} WHERE publication_id=?',
                                  (second['publication_id'],)).fetchone()[0]
                      for name in ('shares', 'calendar', 'factor', 'suspension'))
    assert changed == 1
    assert read_reference_day(path, first['publication_id'], '600519.SH', '2026-09-02')['suspension_status'] == 'no_matching_record'
    assert read_reference_day(path, second['publication_id'], '600519.SH', '2026-09-02')['suspension_status'] == 'observed_suspended'
