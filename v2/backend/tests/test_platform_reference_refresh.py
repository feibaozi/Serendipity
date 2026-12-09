from datetime import date, datetime
from zoneinfo import ZoneInfo
import json
from pathlib import Path
import sqlite3

import pyarrow as pa
import pyarrow.parquet as pq
import pytest

from app.platform_data.daily_update import run_daily_update
from app.platform_data.daily_products import create_daily_product, read_daily_product, set_daily_product_paused
from app.platform_data.daily_reader import stock_daily_product_reader, stock_daily_reader
from app.platform_data.reference_import import prepare_reference_import, publish_reference_import


def write(root, name, rows):
    path = root / name
    path.parent.mkdir(parents=True, exist_ok=True)
    pq.write_table(pa.Table.from_pylist(rows), path)


def calendar(root, state=0):
    write(root, 'trade_calendar/full/all.parquet', [
        dict(exchange=exchange, cal_date=date(2026, 9, day), is_open=state if exchange == 'SSE' and day == 2 else 1, confirmed=True)
        for exchange in ('SSE', 'SZSE') for day in (1, 2)])


@pytest.fixture
def setup(tmp_path):
    source = tmp_path / 'source'
    symbols = ['600519.XSHG', '600000.XSHG', '000001.XSHE']
    write(source, 'cn_governance/listing_identity/full/all.parquet', [
        dict(symbol=s, code6=s[:6], market='SZ' if s.endswith('XSHE') else 'SH', listing_date=date(2000, 1, 1)) for s in symbols])
    write(source, 'cn_daily_full/full/2026-09.parquet', [
        dict(symbol=s, ts=int(datetime(2026, 9, 1, tzinfo=ZoneInfo('Asia/Shanghai')).timestamp()*1000),
             open=10., high=12., low=9., close=11., volume=100., amount=1100.) for s in symbols])
    calendar(source)
    config = dict(symbols=symbols, start_date='2026-09-01', end_date='2026-09-02',
        qdc_daily=dict(source_root=source, store_path=tmp_path / 'daily.sqlite', volume_unit='shares', amount_unit='yuan', unit_evidence='fixture'))
    first = run_daily_update(config)
    ref = tmp_path / 'reference.sqlite'
    initial = publish_reference_import(ref, prepare_reference_import(source, symbols, '2026-09-01', '2026-09-02'))
    store = config['qdc_daily']['store_path']
    create_daily_product(store, 'all', purpose='observation', publication_id=first['publication_id'], reference_path=ref, reference_publication_id=initial['publication_id'])
    # Independent products have distinct stable windows/securities, sharing the same exchange calendar.
    from app.platform_data.daily_store import import_daily, read_daily
    for name, symbol in [('a', symbols[0]), ('b', symbols[1]), ('sz', symbols[2])]:
        row = read_daily(store, instrument_id=symbol, start='2026-09-01', end='2026-09-01')[0]
        pub = import_daily(store, [row], batch_key=name, input_manifest=dict(symbols=[symbol], aliases={symbol:symbol}, start='2026-09-01', end='2026-09-02'))
        create_daily_product(store, name, purpose='observation', publication_id=pub['id'], reference_path=ref, reference_publication_id=initial['publication_id'])
    return source, store, ref, config, first, initial


def test_calendar_projection_skips_unconsumed_files_and_rejects_source_target(setup):
    source, _, _, _, _, _ = setup
    (source / 'cn_adj_factor/full').mkdir(parents=True)
    (source / 'cn_adj_factor/full/all.parquet').write_text('broken unused factor')
    prepared = prepare_reference_import(source, ['600519.XSHG'], '2026-09-01', '2026-09-02', components=['calendar'])
    assert prepared['data']['factors'] == []
    assert prepared['manifest']['missing_files'] == []
    with pytest.raises(ValueError, match='source root'):
        publish_reference_import(source / 'forbidden.sqlite', prepared)
    assert not (source / 'forbidden.sqlite').exists()


def test_reused_daily_advances_shared_calendar_without_restarting_current_reader(setup):
    source, store, ref, config, first, initial = setup
    current = stock_daily_product_reader(store, 'a')
    fixed = stock_daily_reader(store, first['publication_id'], reference_path=ref, reference_publication_id=initial['publication_id'])
    assert current('600519.XSHG')['data']['observation_coverage']['status'] == 'observed_complete'
    calendar(source, 1)
    # Smaller update/another stock must not replace A's stable exchange or window.
    config['symbols'] = ['600000.XSHG']
    result = run_daily_update(config)
    assert result['status'] == 'succeeded'
    for product in ('a', 'b', 'all'):
        assert read_daily_product(store, product)['reference_publication_id'] > initial['publication_id']
    assert read_daily_product(store, 'sz')['reference_publication_id'] == initial['publication_id']
    coverage = current('600519.XSHG')['data']['observation_coverage']
    assert coverage['status'] == 'partial'
    assert coverage['missing_observation_days'] == ['2026-09-02']
    assert fixed('600519.XSHG')['data']['observation_coverage']['status'] == 'observed_complete'
    version = read_daily_product(store, 'a')['reference_publication_id']
    assert run_daily_update(config)['reused'] is True
    assert read_daily_product(store, 'a')['reference_publication_id'] == version


@pytest.mark.parametrize('change_price', [False, True])
def test_daily_commit_failure_keeps_old_combination_and_retry_reuses_reference(setup, change_price):
    source, store, ref, config, _, initial = setup
    calendar(source, 1)
    if change_price:
        path = source / 'cn_daily_full/full/2026-09.parquet'
        rows = pq.read_table(path).to_pylist()
        rows[0]['volume'] = 200.
        pq.write_table(pa.Table.from_pylist(rows), path)
    with sqlite3.connect(store) as conn:
        before = {t: conn.execute(f'SELECT * FROM {t}').fetchall() for t in ('daily_revision', 'daily_publication', 'daily_pending', 'daily_product')}
    with sqlite3.connect(store) as conn:
        conn.execute("CREATE TRIGGER fail_ref BEFORE UPDATE OF reference_publication_id ON daily_product WHEN new.product_id='b' BEGIN SELECT RAISE(ABORT,'ref pointer failure'); END")
    with pytest.raises(sqlite3.IntegrityError, match='ref pointer failure'):
        run_daily_update(config)
    assert read_daily_product(store, 'a')['reference_publication_id'] == initial['publication_id']
    with sqlite3.connect(store) as conn:
        assert before == {t: conn.execute(f'SELECT * FROM {t}').fetchall() for t in before}
    with sqlite3.connect(ref) as conn:
        count = conn.execute('SELECT COUNT(*) FROM reference_publication').fetchone()[0]
    with sqlite3.connect(store) as conn:
        conn.execute('DROP TRIGGER fail_ref')
    run_daily_update(config)
    with sqlite3.connect(ref) as conn:
        assert conn.execute('SELECT COUNT(*) FROM reference_publication').fetchone()[0] == count
    assert read_daily_product(store, 'a')['reference_publication_id'] > initial['publication_id']


def test_pause_resume_catches_up_calendar_by_actual_dependency(setup):
    source, store, _, config, _, initial = setup
    set_daily_product_paused(store, 'a', 'inspect')
    calendar(source, 1)
    run_daily_update(config)
    assert read_daily_product(store, 'a')['reference_publication_id'] == initial['publication_id']
    resumed = set_daily_product_paused(store, 'a', None)
    assert resumed['reference_publication_id'] > initial['publication_id']
    assert resumed['production_enabled'] is False


def test_bad_calendar_preserves_source_evidence_and_price_can_commit(setup):
    source, store, _, config, _, initial = setup
    broken = source / 'trade_calendar/full/all.parquet'
    broken.write_bytes(b'corrupted calendar input')
    result = run_daily_update(config)
    assert result['status'] == 'succeeded'
    outcome = result['reference_updates'][0]
    assert outcome['status'] == 'not_updated'
    evidence = json.loads(Path(outcome['evidence_path']).read_text(encoding='utf-8'))
    assert evidence['price_publication_blocked'] is False
    assert (Path(outcome['evidence_path']).parent / 'trade_calendar/full/all.parquet').read_bytes() == b'corrupted calendar input'
    assert read_daily_product(store, 'a')['reference_publication_id'] == initial['publication_id']


def test_same_calendar_new_container_and_unrelated_date_do_not_advance_product(setup):
    source, store, ref, config, _, initial = setup
    # New publication with the same values is metadata only, not a new dependency.
    run_daily_update(config)
    assert read_daily_product(store, 'a')['reference_publication_id'] == initial['publication_id']
    other = prepare_reference_import(source, config['symbols'], '2026-09-01', '2026-09-02', components=['calendar'])
    other['data']['calendar'] = [('SSE', '2026-10-01', 1, True)]
    publish_reference_import(ref, other)
    set_daily_product_paused(store, 'a', 'review')
    assert set_daily_product_paused(store, 'a', None)['reference_publication_id'] == initial['publication_id']


def test_missing_calendar_keeps_reference_and_reports_reason(setup):
    source, store, _, config, _, initial = setup
    (source / 'trade_calendar/full/all.parquet').unlink()
    result = run_daily_update(config)
    assert result['status'] == 'succeeded'
    assert result['reference_updates'][0]['status'] == 'not_updated'
    assert read_daily_product(store, 'a')['reference_publication_id'] == initial['publication_id']


def test_calendar_only_keeps_price_pending_acknowledged_and_real_price_change_notifies(setup):
    source, store, _, config, first, _ = setup
    from app.platform_data.daily_store import acknowledge_pending, read_pending
    acknowledge_pending(store, first['publication_id'])
    calendar(source, 1)
    result = run_daily_update(config)
    assert result['reused'] is True
    assert read_pending(store) == []
    path = source / 'cn_daily_full/full/2026-09.parquet'
    rows = pq.read_table(path).to_pylist()
    rows[0]['volume'] = 200.
    pq.write_table(pa.Table.from_pylist(rows), path)
    changed = run_daily_update(config)
    pending = read_pending(store)
    assert [p['publication_id'] for p in pending] == [changed['publication_id']]
    assert pending[0]['changed_keys'] == [dict(instrument_id='600519.XSHG', trade_day='2026-09-01')]


def test_smaller_calendar_batch_does_not_erase_stable_product_calendar_window(setup):
    source, store, _, config, _, _ = setup
    rows = pq.read_table(source / 'trade_calendar/full/all.parquet').to_pylist()
    rows[0]['is_open'] = 0
    write(source, 'trade_calendar/full/all.parquet', rows)
    config.update(symbols=['600000.XSHG'], end_date='2026-09-01')
    run_daily_update(config)
    coverage = stock_daily_product_reader(store, 'a')('600519.XSHG')['data']['observation_coverage']
    assert coverage['unknown_calendar_days'] == []
    assert coverage['observations_on_closed_days'] == ['2026-09-01']
    assert coverage['status'] == 'partial'
