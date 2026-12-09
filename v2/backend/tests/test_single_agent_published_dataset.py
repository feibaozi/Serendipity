import json
import pytest
import pyarrow.parquet as pq

from app.platform_data.daily_store import initialize, import_daily
from app.platform_data.daily_products import create_daily_product, set_daily_product_paused
from app.research_lab import single_agent_dataset as datasets


@pytest.fixture
def published(tmp_path, monkeypatch):
    path = tmp_path / 'daily.sqlite'
    initialize(path)
    row = dict(instrument_id='600519.XSHG', trade_day='2026-09-01',
               open=10, high=12, low=9, close=11, volume=100, amount=None)
    manifest = dict(aliases={'600519.SH': '600519.XSHG'}, symbols=['600519.XSHG'],
                    start='2026-09-01', end='2026-09-30', source_units={'amount': 'unconfirmed'})
    first = import_daily(path, [row], batch_key='first', input_manifest=manifest)
    create_daily_product(path, 'monthly', purpose='research', publication_id=first['id'])
    monkeypatch.setattr(datasets, 'get_daily_facts_path', lambda: path)
    def unexpected():
        raise AssertionError('Published input must not scan raw library history')
    monkeypatch.setattr(datasets.library_metadata, '_build_catalogue', unexpected)
    return path, row, manifest, first


def test_prepare_metadata_only_then_materialize_frozen_version(published, tmp_path):
    path, row, manifest, first = published
    selection = dict(publication_id=first['id'], symbol='600519.SH', start='2026-09-01',
                     end='2026-09-30', columns=['volume'])
    prepared = datasets.prepare(tmp_path, {'daily': selection})
    assert prepared['coverage_status'] == 'metadata_prepared_not_observed'
    assert not list(tmp_path.rglob('*.parquet'))
    import_daily(path, [{**row, 'volume': 200}], batch_key='revised', input_manifest=manifest)
    copies = datasets.materialize(tmp_path, prepared['dataset_handle'])
    assert pq.read_table(copies['daily'] / 'input.parquet')['volume'].to_pylist() == [100]
    assert datasets.materialize(tmp_path, prepared['dataset_handle']) == copies
    (copies['daily'] / 'input.parquet').write_bytes(b'changed')
    with pytest.raises(ValueError, match='copy changed'):
        datasets.materialize(tmp_path, prepared['dataset_handle'])


def test_published_scope_is_explicit(published, tmp_path):
    _, _, _, first = published
    with pytest.raises(ValueError, match='outside published'):
        datasets.prepare(tmp_path, {'daily': dict(publication_id=first['id'], symbol='other',
            start='2026-09-01', end='2026-09-30', columns=['volume'])})
    catalogue = datasets.published_daily_catalogue()
    assert catalogue['products'][0]['publication_id'] == first['id']
    summary = catalogue['products'][0]
    assert 'metadata' not in summary and 'fingerprint' not in summary
    assert summary['columns']['volume'] == 'shares' and summary['columns']['amount'] == 'yuan'
    assert datasets.published_daily_catalogue(first['id'])['publication']['metadata']['aliases']


def test_normal_registered_tools_prepare_published_input(published, tmp_path, monkeypatch):
    from app.research_lab import single_agent
    monkeypatch.setattr(single_agent.shared, 'cache', lambda: tmp_path / 'cache')
    tools = {tool.name: tool for tool in single_agent.research_tools(tmp_path, object())}
    available = tools['published_daily_catalogue'].invoke({})
    product = available['products'][0]['product_id']
    result = tools['prepare_dataset'].invoke({'inputs': {'daily': dict(
        product_id=product, symbol='600519.SH', start='2026-09-01',
        end='2026-09-30', columns=['volume'])}})
    assert result['status'] == 'prepared'
    assert not list(tmp_path.rglob('*.parquet'))
    path, row, manifest, _ = published
    import_daily(path, [{**row, 'volume': 200}], batch_key='tool-revision', input_manifest=manifest)
    copies = datasets.materialize(tmp_path, result['dataset_handle'])
    assert pq.read_table(copies['daily'] / 'input.parquet')['volume'].to_pylist() == [100]


def test_catalogue_first_page_exposes_compact_published_products(published, tmp_path, monkeypatch):
    from app.research_lab import single_agent
    root = tmp_path / 'raw-source'
    (root / '.qdc').mkdir(parents=True)
    (root / '.qdc/marker.json').write_text('{}')
    (root / '数据字典.json').write_text('{}')
    monkeypatch.setattr(single_agent.shared, 'cache', lambda: tmp_path / 'cache')
    monkeypatch.setattr(datasets.library_metadata, '_source_root', lambda: root)
    monkeypatch.setattr(single_agent.ToolResults, 'invoke', lambda *args, **kwargs:
        dict(items=[], page={'total': 0}, catalogue_version='fixture'))
    tools = {tool.name: tool for tool in single_agent.research_tools(tmp_path, object())}
    first = tools['catalogue'].invoke({'query': '日线', 'offset': 0})
    summary = first['published_products']['products'][0]
    assert summary['publication_id'] == published[3]['id']
    assert summary['symbols'] == ['600519.XSHG']
    assert 'prepare_input' in first['published_products']
    assert 'input_manifest' not in json.dumps(first) and 'source_manifest' not in json.dumps(first)
    assert 'published_products' not in tools['catalogue'].invoke({'offset': 10})


def test_product_prepare_freezes_full_scope_before_and_after_small_revision(published, tmp_path):
    path, row, manifest, first = published
    import_daily(path, [{**row, 'trade_day': '2026-09-30', 'volume': 300}],
                 batch_key='month-end', input_manifest=manifest)
    selection = dict(product_id='monthly', symbol='600519.SH', start='2026-09-01',
                     end='2026-09-30', columns=['close', 'volume', 'amount'])
    before = datasets.prepare(tmp_path, {'daily': selection})
    fixed = datasets.read(tmp_path, before['dataset_handle'])['inputs']['daily']
    small_manifest = dict(aliases={'600519.XSHG': '600519.XSHG'}, symbols=['600519.XSHG'],
                          start='2026-09-01', end='2026-09-01')
    revised = import_daily(path, [{**row, 'volume': 200}], batch_key='small-revision',
                           input_manifest=small_manifest)
    old_copies = datasets.materialize(tmp_path, before['dataset_handle'])
    old_file = old_copies['daily'] / 'input.parquet'
    old_bytes = old_file.read_bytes()
    assert pq.read_table(old_file)['volume'].to_pylist() == [100, 300]
    assert fixed['selection']['publication_id'] < revised['id']
    after = datasets.prepare(tmp_path, {'daily': selection})
    new_entry = datasets.read(tmp_path, after['dataset_handle'])['inputs']['daily']
    assert new_entry['selection']['publication_id'] == revised['id']
    new_copies = datasets.materialize(tmp_path, after['dataset_handle'])
    table = pq.read_table(new_copies['daily'] / 'input.parquet')
    assert table['volume'].to_pylist() == [200, 300]
    assert table['amount'].to_pylist() == [None, None]
    snapshot_manifests = [json.loads(p.read_text()) for p in
                          (tmp_path / 'datasets/published-snapshots').glob('*/manifest.json')]
    assert all(x['selection']['units'] == dict(close='source_value', volume='shares', amount=None)
               for x in snapshot_manifests)
    assert old_file.read_bytes() == old_bytes
    summaries = datasets.published_daily_catalogue()['products']
    assert len(summaries) == 1 and summaries[0]['end'] == '2026-09-30'
    assert summaries[0]['columns']['close'] == 'source_value'
    assert 'files' not in json.dumps(summaries) and 'fingerprint' not in json.dumps(summaries)


@pytest.mark.parametrize('extra', [{}, {'publication_id': 1, 'product_id': 'monthly'}])
def test_published_selection_requires_one_version_selector(published, tmp_path, extra):
    with pytest.raises(ValueError):
        datasets._published_entry(dict(symbol='600519.SH', start='2026-09-01',
            end='2026-09-30', columns=['volume'], **extra))


def test_prepare_resolves_each_product_once(published, tmp_path, monkeypatch):
    from app.platform_data import daily_products
    original = daily_products.read_daily_product
    calls = []
    def read_once(*args):
        calls.append(args)
        return original(*args)
    monkeypatch.setattr(daily_products, 'read_daily_product', read_once)
    selection = dict(product_id='monthly', symbol='600519.SH', start='2026-09-01',
                     end='2026-09-30', columns=['volume'])
    datasets.prepare(tmp_path, dict(first=selection, second=selection))
    assert len(calls) == 1


def test_catalogue_and_new_prepare_keep_paused_product_version(published, tmp_path):
    path, row, manifest, first = published
    set_daily_product_paused(path, 'monthly', 'review revision')
    import_daily(path, [{**row, 'volume': 200}], batch_key='paused-revision', input_manifest=manifest)
    summary = datasets.published_daily_catalogue()['products'][0]
    assert summary['pause_reason'] == 'review revision' and summary['publication_id'] == first['id']
    prepared = datasets.prepare(tmp_path, {'daily': dict(product_id='monthly', symbol='600519.SH',
        start='2026-09-01', end='2026-09-30', columns=['volume'])})
    copies = datasets.materialize(tmp_path, prepared['dataset_handle'])
    assert pq.read_table(copies['daily'] / 'input.parquet')['volume'].to_pylist() == [100]
