"""Research range is not an operator menu; real values stay in approved local copies."""
from datetime import date, datetime
from pathlib import Path

import pyarrow as pa
import pyarrow.dataset as ds
import pyarrow.parquet as pq
import pytest

from app.research_lab import single_agent_dataset as data


def install_source(monkeypatch, root, table, count=1):
    root.mkdir()
    partitions = []
    for index in range(count):
        path = root / f'{index}.parquet'
        pq.write_table(table, path)
        partitions.append(dict(partition=path.name, bytes=path.stat().st_size,
            date_range_known=True, date_min='2099-01-01', date_max='2099-12-31'))
    item = dict(candidate_id='library_' + 'e' * 64, dataset_folder='.', fields=[], partitions=partitions)
    monkeypatch.setattr(data.library_metadata, '_source_root', lambda: root)
    monkeypatch.setattr(data.library_metadata, '_build_catalogue', lambda: ({'version': 'synthetic'}, [item]))
    return item


def test_wide_many_partition_many_symbol_multi_year_inputs_stream_without_row_cap(tmp_path, monkeypatch):
    table = pa.table({'object key': [index % 70 for index in range(1500)],
                     'date key': [date(2025, 1, 2)] * 1500,
                     'large integer': [2**60 + 3] * 1500,
                     **{f'raw metric ({i})': list(range(1500)) for i in range(24)}})
    root = tmp_path / 'source'
    item = install_source(monkeypatch, root, table, count=70)
    before = {path: (path.stat().st_size, path.stat().st_mtime_ns) for path in root.glob('*.parquet')}
    selection = dict(candidate_id=item['candidate_id'], symbol_field='object key', date_field='date key',
        symbols=[str(i) for i in range(70)], start='2024-01-01', end='2026-12-31',
        columns={'large integer': 'large integer', **{f'metric ({i})': f'raw metric ({i})' for i in range(24)}})
    directory = tmp_path / 'session'
    with monkeypatch.context() as restricted:
        restricted.setattr(ds, 'dataset', lambda *a, **kw: pytest.fail('prepare must only read metadata'))
        prepared = data.prepare(directory, {f'input/{i}': selection for i in range(5)})
    assert not prepared['answer_computed']
    assert len(prepared['schemas']) == 5
    assert len(prepared['schemas']['input/0']) == 27  # Selected fields plus automatic keys.
    files = data.materialize(directory, prepared['dataset_handle'])
    assert set(files) == set(prepared['schemas'])
    for folder in files.values():
        dataset = ds.dataset(folder, format='parquet')
        assert dataset.count_rows() == 105000
        assert dataset.schema.field('large integer').type == pa.int64()
        row = dataset.head(1, columns=['large integer', 'date key']).to_pylist()[0]
        assert row == {'large integer': 2**60 + 3, 'date key': date(2025, 1, 2)}
    assert before == {path: (path.stat().st_size, path.stat().st_mtime_ns) for path in before}
    monkeypatch.setattr(ds, 'dataset', lambda *a, **kw: pytest.fail('complete current copy must be reused'))
    assert data.materialize(directory, prepared['dataset_handle']) == files


def test_coverage_has_no_legacy_scope_menu_and_reads_only_keys(tmp_path, monkeypatch):
    from app.research_lab import single_agent_tools
    table = pa.table({'code': [f'X/{i}' for i in range(70)],
                      'day': ['2025-01-02T12:00:00'] * 70, 'private_metric': [999.] * 70})
    item = install_source(monkeypatch, tmp_path / 'source', table)
    original = ds.dataset
    projections = []

    class KeysOnly:
        def __init__(self, value): self.value = value
        def scanner(self, **kwargs):
            projections.append(kwargs['columns'])
            assert set(kwargs['columns']) == {'code', 'day'}
            return self.value.scanner(**kwargs)

    monkeypatch.setattr(ds, 'dataset', lambda *a, **kw: KeysOnly(original(*a, **kw)))
    result = single_agent_tools.coverage(item['candidate_id'], 'code', 'day',
        [f'X/{i}' for i in range(70)], '2024-01-01', '2026-12-31')
    assert result['matching_rows'] == 70 and result['scan_complete']
    assert not result['answer_computed'] and projections


def test_copy_budget_failure_never_publishes_a_partial_dataset(tmp_path, monkeypatch):
    item = install_source(monkeypatch, tmp_path / 'source', pa.table(
        {'code': ['X'], 'day': ['2026-01-02T12:30:00'], 'value': [123.]}))
    directory = tmp_path / 'session'
    ready = data.prepare(directory, {'sample': dict(candidate_id=item['candidate_id'],
        symbol_field='code', date_field='day', symbols=['X'], start='2026-01-02', end='2026-01-02',
        columns={'value': 'value'})})
    with pytest.raises(ValueError, match='budget'):
        data.materialize(directory, ready['dataset_handle'], budget_bytes=1)
    assert not (directory / 'datasets' / (ready['dataset_handle'] + '-files')).exists()


def test_epoch_timezone_is_general_and_selected_storage_types_are_preserved(tmp_path, monkeypatch):
    from zoneinfo import ZoneInfo
    instant = int(datetime(2026, 1, 2, 12, tzinfo=ZoneInfo('America/New_York')).timestamp() * 1000)
    item = install_source(monkeypatch, tmp_path / 'source', pa.table(
        {'code': ['X/Y'], 'epoch': [instant], 'value': [2**60 + 3]}))
    directory = tmp_path / 'session'
    ready = data.prepare(directory, {'sample': dict(candidate_id=item['candidate_id'],
        symbol_field='code', date_field='epoch', symbols=['X/Y'], start='2026-01-02', end='2026-01-02',
        timestamp_transform={'unit': 'milliseconds', 'timezone': 'America/New_York'},
        columns={'value': 'value'})})
    files = data.materialize(directory, ready['dataset_handle'])
    row = ds.dataset(files['sample'], format='parquet').to_table().to_pylist()[0]
    assert row == {'value': 2**60 + 3, 'code': 'X/Y', 'epoch': instant}
