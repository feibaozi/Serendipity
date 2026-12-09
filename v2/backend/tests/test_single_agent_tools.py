import pyarrow as pa
import pyarrow.parquet as pq
import pytest
from app.research_lab import single_agent_tools as tools


def test_coverage_reads_keys_despite_inaccurate_declared_range(tmp_path, monkeypatch):
    folder = tmp_path / 'source'
    folder.mkdir()
    pq.write_table(pa.table({'symbol': ['X'], 'date': ['2025-01-02'],
                            'metric': [123.]}), folder / 'part.parquet')
    candidate = 'library_' + 'a' * 64
    monkeypatch.setattr(tools.library_metadata, '_build_catalogue', lambda:
        ({'version': 'v'}, [dict(candidate_id=candidate, dataset_folder='source',
          partitions=[dict(partition='part.parquet', bytes=(folder/'part.parquet').stat().st_size, date_min='2026-01-01')])]))
    monkeypatch.setattr(tools.library_metadata, '_source_root', lambda: tmp_path)
    result = tools.coverage(candidate, 'symbol', 'date', ['X'], '2025-01-01', '2025-01-31')
    assert result['matching_rows'] == 1
    assert result['scan_complete']
    assert not result['answer_computed']

