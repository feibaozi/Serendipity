import pytest
from concurrent.futures import ThreadPoolExecutor
from app.research_lab.single_agent_cache import ToolResults


def test_reuses_normalized_scope_and_rechecks_authority(tmp_path):
    cache = ToolResults(tmp_path)
    calls = []
    def compute():
        calls.append(1)
        return {'scan_complete': True, 'matching_rows': 7}
    allow = lambda: None
    args = {'symbols': ['Y','X','X']}
    cache.invoke('coverage', args, 'v1', allow, compute)
    assert cache.invoke('coverage', {'symbols':['X','Y']}, 'v1', allow, compute)['reused']
    assert len(calls) == 1
    cache.invoke('coverage', args, 'v2', allow, compute)
    cache.invoke('coverage', {'symbols':['Z']}, 'v2', allow, compute)
    assert len(calls) == 3
    def denied():
        raise PermissionError('Revoked')
    with pytest.raises(PermissionError):
        cache.invoke('coverage', args, 'v1', denied, compute)


def test_partial_scan_is_not_reused(tmp_path):
    cache = ToolResults(tmp_path)
    calls = []
    def compute():
        calls.append(1)
        return {'scan_complete': False}
    for _ in range(2):
        cache.invoke('coverage', {}, 'v', lambda: None, compute)
    assert len(calls) == 2


def test_same_batch_duplicate_executes_once(tmp_path):
    cache = ToolResults(tmp_path)
    executions = []
    def invoke(_):
        return cache.invoke('coverage', {}, 'v', lambda: None,
            lambda: executions.append(1) or {'scan_complete': True})
    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(invoke, range(2)))
    assert len(executions) == 1
    assert sum(r.get('reused', False) for r in results) == 1
def test_all_object_cache_preserves_null_and_distinguishes_empty_selection(tmp_path):
    from app.research_lab.single_agent_cache import ToolResults
    cache = ToolResults(tmp_path)
    calls = []
    def calculate():
        calls.append('read keys')
        return {'observed': len(calls)}
    first = cache.invoke('coverage', {'symbols': None}, 'source', lambda: None, calculate)
    again = cache.invoke('coverage', {'symbols': None}, 'source', lambda: None, calculate)
    empty = cache.invoke('coverage', {'symbols': []}, 'source', lambda: None, calculate)
    assert first['observed'] == again['observed'] == 1 and empty['observed'] == 2
    assert not first.get('reused') and again['reused'] and not empty.get('reused')
    assert len(calls) == 2

