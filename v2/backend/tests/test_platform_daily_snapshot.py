import hashlib
import json

import pyarrow.parquet as pq
import pytest

from app.platform_data.daily_snapshot import freeze_daily_snapshot
from app.platform_data.daily_store import initialize, import_daily


@pytest.fixture
def published(tmp_path):
    store = tmp_path / 'facts.sqlite'
    initialize(store)
    row = dict(instrument_id='600519.XSHG', trade_day='2026-09-01',
               open=10, high=12, low=9, close=11, volume=100, amount=1100)
    manifest = dict(aliases={'600519.SH': '600519.XSHG'}, symbols=['600519.XSHG'],
                    start='2026-09-01', end='2026-09-30')
    first = import_daily(store, [row], batch_key='first', input_manifest=manifest)
    return store, first['id'], row, manifest


def freeze(published, tmp_path, **changes):
    store, publication, _, _ = published
    selection = dict(symbol='600519.SH', start='2026-09-01', end='2026-09-30',
                     columns=['volume'], output_directory=tmp_path / 'snapshots')
    selection.update(changes)
    return freeze_daily_snapshot(store, publication, **selection)


def test_snapshot_reuses_and_keeps_frozen_values_after_revision(published, tmp_path):
    first = freeze(published, tmp_path)
    assert first['row_count'] == 1 and not first['reused']
    store, _, row, manifest = published
    import_daily(store, [{**row, 'volume': 200}], batch_key='changed', input_manifest=manifest)
    assert freeze(published, tmp_path)['reused']
    assert pq.read_table(first['path']).column('volume').to_pylist() == [100.0]
    saved = json.loads(first['manifest_path'].read_text(encoding='utf-8'))
    assert saved['selection']['coverage'] == 'observed_rows_only'
    assert saved['selection']['units'] == {'volume': 'shares'}
    assert saved['selection']['calculation_authorized'] is False


def test_altered_parquet_rejected(published, tmp_path):
    result = freeze(published, tmp_path)
    result['path'].write_bytes(b'changed')
    with pytest.raises(ValueError, match='content changed'):
        freeze(published, tmp_path)


def test_price_units_are_source_values_and_null_amount_has_no_unit(published, tmp_path):
    store, publication, row, manifest = published
    null_pub = import_daily(store, [{**row, 'amount': None}], batch_key='null-amount',
                            input_manifest=manifest)
    result = freeze_daily_snapshot(store, null_pub['id'], symbol='600519.SH',
        start='2026-09-01', end='2026-09-30', columns=['open', 'close', 'volume', 'amount'],
        output_directory=tmp_path / 'snapshots')
    saved = json.loads(result['manifest_path'].read_text(encoding='utf-8'))
    assert saved['selection']['units'] == dict(open='source_value', close='source_value',
                                              volume='shares', amount=None)
    assert pq.read_table(result['path'])['amount'].to_pylist() == [None]


def test_existing_price_snapshot_bytes_are_not_rewritten(published, tmp_path):
    result = freeze(published, tmp_path, columns=['close', 'amount'])
    saved = json.loads(result['manifest_path'].read_text(encoding='utf-8'))
    assert saved['selection']['units'] == dict(close='source_value', amount='yuan')
    # Represent an artifact written before price units were corrected.
    saved['selection']['units']['close'] = 'yuan'
    encoded = json.dumps(saved['selection'], sort_keys=True, ensure_ascii=False, indent=2).encode()
    old_directory = result['path'].parent.with_name(hashlib.sha256(encoded).hexdigest())
    result['path'].parent.rename(old_directory)
    (old_directory / 'manifest.json').write_text(json.dumps(saved), encoding='utf-8')
    old_bytes = {name: (old_directory / name).read_bytes() for name in ('manifest.json', 'input.parquet')}
    current = freeze(published, tmp_path, columns=['close', 'amount'])
    assert current['path'].parent != old_directory
    assert all((old_directory / name).read_bytes() == content for name, content in old_bytes.items())


@pytest.mark.parametrize('selection,message', [
    ({'symbol': 'unknown'}, 'Security absent'),
    ({'start': '2026-08-31'}, 'exceed'),
    ({'end': '2026-10-01'}, 'exceed'),
    ({'start': '2026-09-02'}, 'No daily observations'),
    ({'columns': ['volume', 'volume']}, 'unique'),
    ({'columns': ['unknown']}, 'unique'),
])
def test_invalid_or_unobserved_selection_rejected(published, tmp_path, selection, message):
    with pytest.raises(ValueError, match=message):
        freeze(published, tmp_path, **selection)
    assert not (tmp_path / 'snapshots').exists()
