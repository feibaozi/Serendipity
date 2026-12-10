"""A bounded qualification failure returns the exact safe reason to its author."""
from datetime import datetime
import hashlib
import json

import pyarrow as pa
import pyarrow.parquet as pq
import pytest

from app.api import research_team_tools as tools
from app.research_lab import catalogue_profile, library_metadata, library_qualification, specialist_rounds
from test_library_metadata import metadata
from test_team_role_receipt_boundaries import prepare_data
from test_library_metadata_tools import env, initial_owner, lead_start


@pytest.mark.parametrize(('variant', 'code'), [
    ('integer', 'timestamp_transform_required'),
    ('timestamp', 'trading_date_unestablished'),
    ('nested', 'scalar_fields_required'),
    ('missing', 'snapshot_field_absent'),
    ('unsafe', None),
])
def test_normal_qualification_receipt_exposes_only_known_semantics(
        initial_owner, metadata, tmp_path, monkeypatch, variant, code):
    state = initial_owner
    columns = dict(symbol=['X'], d=['2026-02-01'], value=[1.0])
    if variant == 'integer':
        columns['d'] = [20260201]
    elif variant == 'timestamp':
        columns['d'] = [datetime(2026, 2, 1)]
    elif variant == 'nested':
        columns['value'] = [[1.0]]
    elif variant == 'missing':
        del columns['value']
    elif variant == 'unsafe':
        def unsafe(*args, **kwargs):
            raise ValueError('library private path C:/forbidden/source.parquet')
        monkeypatch.setattr(catalogue_profile, 'scan', unsafe)
    local = metadata
    folder = local / 'alpha' / 'full'
    pq.write_table(pa.table(columns), folder / 'part.parquet')
    sku_path = local / 'alpha' / '.sku.json'
    sku = json.loads(sku_path.read_text(encoding='utf-8'))
    source = folder / 'part.parquet'
    sku['parts']['full/part.parquet'].update(sha256=hashlib.sha256(source.read_bytes()).hexdigest(), bytes=source.stat().st_size)
    sku_path.write_text(json.dumps(sku), encoding='utf-8')
    library_qualification.admit(state['root'], local, authority_ref='fixed-library-qualification')
    candidate = next(i for i in library_metadata.discover()['items'] if i['logical_key'] == 'alpha')
    task, packet = prepare_data(state)
    raw = dict(tool_request=dict(op='library_qualify', candidate_id=candidate['candidate_id'],
        symbol_field='symbol', date_field='d', symbols=['X'], fields=['value'], start='2026-02-01', end='2026-02-02'))
    state['outputs'].append(raw)
    assert state['provider'].role('data', packet) == raw
    args = state['root'], state['project'], state['version'], task['task_id'], packet['binding'], state['chain'], 1, raw
    result = tools.accept(*args, turn=0)
    assert result['status'] == 'rejected'
    if code:
        assert result['code'] == code
        assert result['reason'] != 'Invalid tool scope or parameters.'
        assert result['observed_coverage_checked'] is result['formal_execution_authorized'] is False
        if variant == 'integer':
            assert result['parameter'] == 'timestamp_transform'
            assert 'unit, timezone and evidence basis' in result['guidance']
        elif variant == 'timestamp':
            assert result['parameter'] == 'date_field'
            assert 'Changing fields, symbols, start or end' in result['guidance']
    else:
        assert result == dict(status='rejected', reason='Invalid tool scope or parameters.')
    with specialist_rounds.read_snapshot(state['path']) as db:
        receipt, = tools.consumed_history(db, state['version'], task['task_id'], packet['binding'], 0)
        assert receipt['result'] == result
        tools.validate_source(db, state['version'], receipt['ref'])
    assert tools.accept(*args, turn=0) == result
