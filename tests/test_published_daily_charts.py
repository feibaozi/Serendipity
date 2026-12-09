import json
import pytest

from scripts.obsidian_market.live_chart import snapshot
from v2.backend.app.platform_data.daily_store import initialize, import_daily


def test_published_daily_chart_reuses_values_and_keeps_old_revision(tmp_path):
    database = tmp_path / 'facts.sqlite'
    initialize(database)
    row = dict(instrument_id='600519.XSHG', trade_day='2026-09-01',
               open=10, high=12, low=9, close=11, volume=100, amount=None)
    manifest = dict(aliases={'600519.SH': '600519.XSHG'}, start='2026-09-01',
                    end='2026-09-30', mapping_version='qdc-daily-v1')
    first = import_daily(database, [row], batch_key='first', input_manifest=manifest)
    selection = dict(publication_id=first['id'], symbol='600519.SH', start='2026-09-01',
                     end='2026-09-30', column='volume')
    archive = tmp_path / 'archive'
    archive.mkdir()
    data = snapshot(database, archive, 'stock_daily_volume', source_mode='published_daily',
                    published_selection=selection)
    original = (archive / (data['revision'] + '.json')).read_bytes()
    second = import_daily(database, [row], batch_key='same-values', input_manifest=manifest)
    same = snapshot(database, archive, 'stock_daily_volume', source_mode='published_daily',
                    published_selection={**selection, 'publication_id': second['id']}, window='all')
    assert same['revision'] == data['revision']
    assert same['requested_publication_id'] == second['id']
    changed = import_daily(database, [{**row, 'volume': 200}], batch_key='changed', input_manifest=manifest)
    new = snapshot(database, archive, 'stock_daily_volume', source_mode='published_daily',
                   published_selection={**selection, 'publication_id': changed['id']})
    assert new['revision'] != data['revision']
    assert new['points'][0]['value'] == 200
    assert (archive / (data['revision'] + '.json')).read_bytes() == original
    assert json.loads(original)['points'][0]['value'] == 100
    assert data['unit'] == '股'
    with pytest.raises(ValueError, match='column'):
        snapshot(database, archive, 'stock_daily_close', source_mode='published_daily',
                 published_selection=selection)
    with pytest.raises(ValueError, match='scope'):
        snapshot(database, archive, 'stock_daily_volume', source_mode='published_daily',
                 published_selection={**selection, 'start': '2026-08-01'})
