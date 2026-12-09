"""Reject malformed author requests before source lookup; enqueue valid work only."""
from contextlib import closing
from copy import deepcopy
import json
from pathlib import Path
import sqlite3

import pytest

from app.api import research_team_tools as tools, research_library_batches as api
from app.research_lab import library_batch as batch
from test_library_metadata_tools import initial_owner, lead_start, env, prepare_data


def valid_request():
    return dict(op='library_batch', source=dict(candidate_id='library_'+'a'*64,
        symbol_field='symbol', date_field='date', fields=['value']),
        generation=dict(kind='distinct_objects_in_window', start='2026-01-01', end='2026-01-02',
            group_size=1, order='binary_ascending', windows=[dict(start='2026-01-01', end='2026-01-02')]),
        adoption=dict(min_rows=1, max_duplicate_keys=0, max_nulls={'value': 0}, reason='Bounded author choice.'),
        on_empty='skip', on_partial='pause', on_condition='skip', on_error='continue')


def invoke(s, task, packet, intent, turn):
    return tools.accept(s['root'], s['project'], s['version'], task['task_id'], packet['binding'],
                        s['chain'], 1, dict(tool_request=intent), turn=turn)


def test_five_original_invalid_requests_have_safe_diagnostics_without_source_or_batch(initial_owner, monkeypatch):
    s = initial_owner
    task, packet = prepare_data(s)
    def forbidden(*args, **kwargs):
        raise AssertionError('Invalid parameters reached source lookup or execution')
    monkeypatch.setattr(api, '_source_identity', forbidden)
    monkeypatch.setattr(api, '_advance', forbidden)
    requests = json.loads((Path(__file__).parent/'fixtures/library_batch_rejected_intents.json').read_text(encoding='utf-8'))
    assert len(requests) == 5
    for turn, request in enumerate(requests):
        result = invoke(s, task, packet, request['intent'], turn)
        assert result['status'] == 'rejected' and result['code'] == 'invalid_batch_parameters'
        assert result['errors'] and all(set(item) == {'loc', 'type'} for item in result['errors'])
        assert 'operation' not in result and 'batch_ref' not in result
        if request['request_binding'].startswith('89ffc') and request['seq'] == 1:
            assert result['errors'] == [dict(loc=['adoption', 'max_nulls'], type='batch_null_limits')]
            assert 'source.fields' in result['guidance']
        with closing(sqlite3.connect(s['path'])) as db:
            assert not db.execute("SELECT 1 FROM sqlite_master WHERE name='library_batches'").fetchone()


def test_parameter_diagnostics_are_bounded_and_do_not_echo_sensitive_inputs(initial_owner, monkeypatch):
    s = initial_owner
    task, packet = prepare_data(s)
    intent = valid_request()
    canary = 'C:/PRIVATE_SOURCE_CANARY/secret'
    intent['source']['symbol_field'] = canary
    intent['adoption']['max_nulls'] = {canary: -1}
    intent.update({canary + str(i): 'SENSITIVE_INPUT_VALUE' for i in range(30)})
    monkeypatch.setattr(api, '_source_identity', lambda *args: pytest.fail('Invalid input reached source lookup'))
    result = invoke(s, task, packet, intent, 0)
    assert result['code'] == 'invalid_batch_parameters'
    assert 1 <= len(result['errors']) <= 12
    assert all(len(item['loc']) <= 8 for item in result['errors'])
    assert canary not in json.dumps(result) and 'SENSITIVE_INPUT_VALUE' not in json.dumps(result)
    assert 'operation' not in result and 'batch_ref' not in result


def test_valid_normal_tool_entry_validates_once_and_only_enqueues(initial_owner, monkeypatch):
    s = initial_owner
    task, packet = prepare_data(s)
    intent = valid_request()
    validations, sources = [], []
    original = batch.Batch.model_validate
    def validate(cls, value, *args, **kwargs):
        validations.append(deepcopy(value))
        return original(value, *args, **kwargs)
    monkeypatch.setattr(batch.Batch, 'model_validate', classmethod(validate))
    monkeypatch.setattr(api, '_source_identity', lambda value: sources.append(value) or dict(catalogue_version='fixed', item_hash='a'*64))
    monkeypatch.setattr(api, '_advance', lambda *args: pytest.fail('Enqueue test executed batch research'))
    token = api._defer_inline.set(True)
    try:
        with pytest.raises(tools.review.RoleReceiptPending, match='local library batch pending'):
            invoke(s, task, packet, intent, 0)
    finally:
        api._defer_inline.reset(token)
    assert validations == [intent] and len(sources) == 1
    with closing(sqlite3.connect(s['path'])) as db:
        document, = db.execute('SELECT document FROM library_batches').fetchone()
        assert json.loads(document)['spec'] == original(intent).model_dump(mode='json')
        assert db.execute('SELECT COUNT(*) FROM library_batch_parts').fetchone()[0] == 0
        assert not db.execute("SELECT 1 FROM specialist_rounds WHERE json_extract(body,'$.event.op')='stage_result'").fetchone()
