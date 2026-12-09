from datetime import date, datetime
import json
import sqlite3
from zoneinfo import ZoneInfo

import pyarrow as pa
import pyarrow.parquet as pq
import pytest

from app.platform_data.daily_import import prepare_daily_import, publish_daily_import
from app.platform_data.daily_store import initialize, read_daily


@pytest.fixture
def source(tmp_path):
    root = tmp_path / 'source'
    identity = root / 'cn_governance/listing_identity/full/all.parquet'
    identity.parent.mkdir(parents=True)
    pq.write_table(pa.Table.from_pylist([{'symbol': '600519.XSHG', 'code6': '600519',
        'market': 'SH', 'listing_date': date(2001, 8, 27)}]), identity)
    daily = root / 'cn_daily_full/full'
    daily.mkdir(parents=True)
    for day in ['2026-08-31', '2026-09-01']:
        row = {'symbol': '600519.XSHG', 'ts': int(datetime.fromisoformat(day).replace(
            tzinfo=ZoneInfo('Asia/Shanghai')).timestamp()*1000),
            'open': 10., 'high': 12., 'low': 9., 'close': 11., 'volume': 3., 'amount': 2.}
        pq.write_table(pa.Table.from_pylist([row]), daily / f'{day[:7]}.parquet')
    return root


def prepare(root, **kwargs):
    return prepare_daily_import(root, ['600519.SH'], '2026-08-31', '2026-09-01',
        volume_unit='lots', amount_unit='ten_thousand_yuan', unit_evidence='fixture contract', **kwargs)


def test_cross_month_alias_units_and_atomic_manifest(source, tmp_path):
    prepared = prepare(source)
    assert [r['trade_day'] for r in prepared['records']] == ['2026-08-31', '2026-09-01']
    assert prepared['records'][0]['volume'] == 300
    assert prepared['records'][0]['amount'] == 20000
    assert len(prepared['manifest']['files']) == 3
    assert prepared['manifest']['aliases'] == {'600519.SH': '600519.XSHG',
        '600519.XSHG': '600519.XSHG', '600519': '600519.XSHG'}
    path = tmp_path / 'store.sqlite'
    initialize(path)
    first = publish_daily_import(path, prepared)
    with sqlite3.connect(path) as conn:
        saved = conn.execute('SELECT input_manifest FROM daily_publication WHERE id=?', (first['id'],)).fetchone()[0]
    assert json.loads(saved) == prepared['manifest']
    assert publish_daily_import(path, prepare(source))['reused']
    assert len(read_daily(path, instrument_id='600519.XSHG', start='2026-08-31',
                          end='2026-09-01', publication_id=first['id'])) == 2


def test_unconfirmed_amount_stays_missing(source):
    prepared = prepare_daily_import(source, ['600519.SH'], '2026-08-31', '2026-09-01',
        volume_unit='shares', amount_unit='unconfirmed', unit_evidence='volume documented; amount unspecified')
    assert prepared['records'][0]['volume'] == 3
    assert all(row['amount'] is None for row in prepared['records'])
    assert any('amount unit unconfirmed' in text for text in prepared['manifest']['limitations'])


def test_unknown_alias_rejected(source):
    with pytest.raises(ValueError, match='Unknown identities'):
        prepare_daily_import(source, ['600519.SZ'], '2026-09-01', '2026-09-01',
            volume_unit='shares', amount_unit='yuan', unit_evidence='fixture')


def test_unknown_units_rejected(source):
    with pytest.raises(ValueError, match='source units'):
        prepare_daily_import(source, ['600519.SH'], '2026-09-01', '2026-09-01',
            volume_unit='unknown', amount_unit='yuan', unit_evidence='fixture')


def test_conflicting_key_rejected_before_publication(source):
    path = source / 'cn_daily_full/full/2026-09.parquet'
    row = pq.read_table(path).to_pylist()[0]
    pq.write_table(pa.Table.from_pylist([row, {**row, 'volume': 5.}]), path)
    with pytest.raises(ValueError, match='Conflicting input'):
        prepare(source)


def test_identity_ambiguity_rejected(source):
    path = source / 'cn_governance/listing_identity/full/all.parquet'
    row = pq.read_table(path).to_pylist()[0]
    pq.write_table(pa.Table.from_pylist([row, {**row, 'symbol': 'OTHER.XSHG'}]), path)
    with pytest.raises(ValueError, match='Ambiguous identity'):
        prepare(source)


def test_earlier_partition_changed_during_selection_rejected(source, monkeypatch):
    from app.platform_data import daily_import
    original = daily_import._read_partition
    first_path = source / 'cn_daily_full/full/2026-08.parquet'
    def read(path, columns, predicate=None):
        rows, info = original(path, columns, predicate)
        if path.name == '2026-09.parquet':
            row = pq.read_table(first_path).to_pylist()[0]
            pq.write_table(pa.Table.from_pylist([{**row, 'volume': 99.}]), first_path)
        return rows, info
    monkeypatch.setattr(daily_import, '_read_partition', read)
    with pytest.raises(ValueError, match='changed during selection'):
        prepare(source)


def test_missing_month_cannot_silently_publish(source, tmp_path):
    (source / 'cn_daily_full/full/2026-08.parquet').unlink()
    prepared = prepare(source)
    assert prepared['manifest']['missing_months'] == ['2026-08']
    with pytest.raises(ValueError, match='Missing monthly'):
        publish_daily_import(tmp_path / 'unused.sqlite', prepared)
    assert not (tmp_path / 'unused.sqlite').exists()
