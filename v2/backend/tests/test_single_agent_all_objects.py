"""All-object selection uses the existing projected, bounded, read-only path."""
import hashlib

import pyarrow as pa
import pyarrow.dataset as ds
import pytest

from test_single_agent_streaming_inputs import install_source
from app.research_lab import single_agent_dataset as data, single_agent_tools, single_agent


@pytest.mark.parametrize('selection,expected', [({}, 2), ({'symbols': None}, 2),
    ({'symbols': []}, 0), ({'symbols': ['X1']}, 1)])
def test_all_explicit_and_empty_scopes_share_date_projection_and_authorization(tmp_path, monkeypatch, selection, expected):
    source = tmp_path / 'source'
    item = install_source(monkeypatch, source, pa.table({'code': ['X1', 'X2', 'X3'],
        'day': ['2026-01-02', '2026-01-03', '2025-12-31'],
        'value': [2**60 + 3] * 3, 'not_selected': [999.] * 3}))
    files = list(source.glob('*.parquet'))
    before = {p: (hashlib.sha256(p.read_bytes()).hexdigest(), p.stat().st_mtime_ns) for p in files}
    spec = dict(candidate_id=item['candidate_id'], symbol_field='code', date_field='day',
                start='2026-01-01', end='2026-01-31', columns={'value': 'value'}, **selection)
    directory = tmp_path / 'session'
    prepared = data.prepare(directory, {'observations': spec})
    folder = data.materialize(directory, prepared['dataset_handle'])['observations']
    result = ds.dataset(folder, format='parquet').to_table()
    assert result.num_rows == expected
    assert result.schema.names == ['value', 'code', 'day']
    assert result['value'].to_pylist() == [2**60 + 3] * expected
    assert before == {p: (hashlib.sha256(p.read_bytes()).hexdigest(), p.stat().st_mtime_ns) for p in files}
    assert data.read(directory, prepared['dataset_handle'])['inputs']['observations']['selection']['symbols'] == selection.get('symbols')


def test_all_object_coverage_still_reads_only_object_and_time_keys(tmp_path, monkeypatch):
    item = install_source(monkeypatch, tmp_path / 'source', pa.table(
        {'code': ['X1', 'X2'], 'day': ['2026-01-02'] * 2, 'private_metric': [999.] * 2}))
    original = ds.dataset
    class KeysOnly:
        def __init__(self, value): self.value = value
        def scanner(self, **kwargs):
            assert set(kwargs['columns']) == {'code', 'day'}
            return self.value.scanner(**kwargs)
    monkeypatch.setattr(ds, 'dataset', lambda *a, **kw: KeysOnly(original(*a, **kw)))
    value = single_agent_tools.coverage(item['candidate_id'], 'code', 'day', None, '2026-01-01', '2026-01-31')
    assert value['matching_rows'] == 2 and value['scope']['symbols'] is None
    assert not value['answer_computed']


def test_public_coverage_contract_can_omit_symbol_list(tmp_path):
    tools = {t.name: t for t in single_agent.research_tools(tmp_path, None)}
    schema = tools['check_coverage'].args_schema.model_json_schema()
    assert 'symbols' not in schema.get('required', [])
    assert schema['properties']['symbols']['default'] is None


def test_public_coverage_all_objects_flows_through_current_authority_and_cache(tmp_path, monkeypatch):
    source = tmp_path / 'source'
    item = install_source(monkeypatch, source, pa.table({'code': ['X1', 'X2'],
        'day': ['2026-01-02'] * 2, 'metric': [999.] * 2}))
    (source / '.qdc').mkdir()
    (source / '.qdc/marker.json').write_text('{}', encoding='utf-8')
    (source / '数据字典.json').write_text('{}', encoding='utf-8')
    directory = tmp_path / 'session'
    monkeypatch.setattr(single_agent.shared, 'cache', lambda: tmp_path / 'cache')
    monkeypatch.setattr(data.library_metadata, '_build_catalogue', lambda *args:
        (dict(version='synthetic', source_id='fixture', dictionary_sha256='', sku_hashes=[]),
         [{**item, 'logical_key': 'fixture', '_search': 'fixture'}]))
    tools = {t.name: t for t in single_agent.research_tools(directory, None)}
    assert tools['catalogue'].invoke({'candidate_id': item['candidate_id']})['candidate_id'] == item['candidate_id']
    args = dict(candidate_id=item['candidate_id'], symbol_field='code', date_field='day',
                start='2026-01-01', end='2026-01-31')
    first = tools['check_coverage'].invoke(args)
    assert first['matching_rows'] == 2 and first['scope']['symbols'] is None
    monkeypatch.setattr(single_agent_tools, 'coverage', lambda *a, **kw: pytest.fail('reuse current complete result'))
    assert tools['check_coverage'].invoke(dict(args, symbols=None))['reused']
