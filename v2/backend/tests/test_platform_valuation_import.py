from datetime import date
import json
import sqlite3

import pyarrow as pa
import pyarrow.parquet as pq
import pytest

from app.platform_data.valuation_import import (
    DEFINITIONS, prepare_valuation_import, publish_valuation_import, read_valuation_day,
)


@pytest.fixture
def source(tmp_path):
    root = tmp_path / 'source'
    identity = root / 'cn_governance/listing_identity/full/all.parquet'
    identity.parent.mkdir(parents=True)
    pq.write_table(pa.Table.from_pylist([dict(symbol='600519.XSHG', code6='600519',
        market='SH', listing_date=date(2001, 8, 27))]), identity)
    fields = [dict(字段=field, 说明=text) for field, text in DEFINITIONS.items()]
    dictionary = {'数据集': [{'文件夹': 'cn_valuation_1d', '表': [
        {'子文件夹': 'full', '字段': fields}]}]}
    (root / '数据字典.json').write_text(json.dumps(dictionary), encoding='utf-8')
    write_rows(root, [valuation()])
    return root


def valuation(**overrides):
    return dict(dict(symbol='600519.XSHG', trade_date='2026-09-01', close=1400.,
        pe_ttm=-4., pb=None, market_cap=10000., circulating_market_cap=8000.), **overrides)


def write_rows(root, rows):
    path = root / 'cn_valuation_1d/full/2026-09.parquet'
    path.parent.mkdir(parents=True, exist_ok=True)
    pq.write_table(pa.Table.from_pylist(rows), path)


def prepare(source, end='2026-09-03'):
    return prepare_valuation_import(source, ['600519.SH'], '2026-09-01', end)


def test_revision_replay_and_old_read(source, tmp_path):
    path = tmp_path / 'valuation.sqlite'
    first = publish_valuation_import(path, prepare(source))
    assert publish_valuation_import(path, prepare(source)) == dict(
        publication_id=first['publication_id'], reused=True, changed_facts=0)
    old = read_valuation_day(path, first['publication_id'], '600519', '2026-09-01')
    assert old['pe_ttm'] == -4
    assert old['pb'] is None
    assert old['units']['market_cap'] == 'yuan'
    write_rows(source, [valuation(close=1500.)])
    second = publish_valuation_import(path, prepare(source))
    assert second['changed_facts'] == 1
    assert read_valuation_day(path, first['publication_id'], '600519.SH', '2026-09-01')['close'] == 1400
    assert read_valuation_day(path, second['publication_id'], '600519.XSHG', '2026-09-01')['close'] == 1500
    with sqlite3.connect(path) as conn:
        assert conn.execute('SELECT COUNT(*) FROM valuation_fact').fetchone()[0] == 2
        assert conn.execute('SELECT COUNT(*) FROM valuation_contract').fetchone()[0] == 1


def test_duplicate_manifest_does_not_duplicate_fact(source, tmp_path):
    path = tmp_path / 'valuation.sqlite'
    publish_valuation_import(path, prepare(source))
    write_rows(source, [valuation(), valuation()])
    prepared = prepare(source)
    assert prepared['manifest']['duplicate_rows'] == 1
    assert publish_valuation_import(path, prepared)['changed_facts'] == 0
    with sqlite3.connect(path) as conn:
        assert conn.execute('SELECT COUNT(*) FROM valuation_fact').fetchone()[0] == 1


def test_conflict_has_no_authoritative_order(source):
    write_rows(source, [valuation(), valuation(close=1401.)])
    with pytest.raises(ValueError, match='Conflicting valuation key'):
        prepare(source)


def test_missing_volume_cannot_replace_previous_publication(source, tmp_path):
    path = tmp_path / 'valuation.sqlite'
    first = publish_valuation_import(path, prepare(source))
    prepared = prepare(source, end='2026-10-01')
    assert prepared['manifest']['missing_files'] == ['cn_valuation_1d/full/2026-10.parquet']
    with pytest.raises(ValueError, match='Missing valuation partitions'):
        publish_valuation_import(path, prepared)
    assert read_valuation_day(path, first['publication_id'], '600519.SH', '2026-09-01')['close'] == 1400


def test_scope_and_unknown_day(source, tmp_path):
    path = tmp_path / 'valuation.sqlite'
    first = publish_valuation_import(path, prepare(source))
    row = read_valuation_day(path, first['publication_id'], '600519.SH', '2026-09-02')
    assert row['status'] == 'missing_observation'
    assert row['close'] is None
    with pytest.raises(ValueError, match='Outside published'):
        read_valuation_day(path, first['publication_id'], '600519.SH', '2026-08-31')
    with pytest.raises(ValueError, match='Unknown valuation publication'):
        read_valuation_day(path, 99, '600519.SH', '2026-09-01')


def test_b_share_currency_not_inferred(source):
    identity = source / 'cn_governance/listing_identity/full/all.parquet'
    pq.write_table(pa.Table.from_pylist([dict(symbol='900901.XSHG', code6='900901',
        market='SH', listing_date=date(2000, 1, 1))]), identity)
    with pytest.raises(ValueError, match='only admits'):
        prepare_valuation_import(source, ['900901.SH'], '2026-09-01', '2026-09-03')


def test_changed_dictionary_and_nonfinite_rejected(source):
    write_rows(source, [valuation(pe_ttm=float('inf'))])
    with pytest.raises(ValueError, match='Nonfinite'):
        prepare(source)
    path = source / '数据字典.json'
    content = json.loads(path.read_text(encoding='utf-8'))
    content['数据集'][0]['表'][0]['字段'][0]['说明'] = 'changed unit'
    path.write_text(json.dumps(content), encoding='utf-8')
    with pytest.raises(ValueError, match='dictionary definitions changed'):
        prepare(source)


def test_source_destination_and_read_stability(source, tmp_path, monkeypatch):
    prepared = prepare(source)
    with pytest.raises(ValueError, match='outside source root'):
        publish_valuation_import(source / 'illegal.sqlite', prepared)
    from app.platform_data import valuation_import
    original = valuation_import._read_partition

    def changing(path, columns, predicate=None):
        rows, info = original(path, columns, predicate)
        if path.name == '2026-09.parquet':
            write_rows(source, [valuation(close=1500.)])
        return rows, info

    monkeypatch.setattr(valuation_import, '_read_partition', changing)
    with pytest.raises(ValueError, match='source changed during selection'):
        prepare(source)
