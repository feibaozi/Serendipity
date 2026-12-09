import hashlib
import json
import pyarrow as pa
import pyarrow.parquet as pq
import pytest
from app.research_lab import single_agent_execution as execution


@pytest.fixture
def prepared(tmp_path, monkeypatch):
    root = tmp_path / 'source'
    root.mkdir()
    file = root / 'part.parquet'
    pq.write_table(pa.table({'symbol': ['X']*4,
        'date': ['2025-01-02','2025-01-03','2025-01-06','2025-01-07'],
        'value': [0., None, 4., 4.]}), file)
    candidate = 'library_'+'a'*64
    source = {'version': 'v'}
    item = dict(candidate_id=candidate, dataset_folder='source',
        partitions=[dict(partition='part.parquet', bytes=file.stat().st_size,
                         sha256=hashlib.sha256(file.read_bytes()).hexdigest())])
    monkeypatch.setattr(execution.library_metadata, '_build_catalogue', lambda: (source, [item]))
    monkeypatch.setattr(execution.library_metadata, '_source_root', lambda: tmp_path)
    directory = tmp_path / 'session'
    directory.mkdir()
    (directory / 'synthetic-trial.json').write_text(json.dumps({
        'result': {'synthetic': True, 'zero_is_valid':True}, 'checks': {'valid_count': True}}))
    selection = dict(op='library_qualify', candidate_id=candidate, symbol_field='symbol',
        date_field='date', symbols=['X'], fields=['value'], start='2025-01-01', end='2025-01-31')
    submitted = execution.publish(directory, 'Numeric description', selection, True)
    assert submitted['formal_execution_authorized'] is False
    plan = json.loads((directory / 'plan.json').read_text(encoding='utf-8'))
    assert 'plan' not in plan
    assert 'unit' not in plan
    assert 'median' in plan['outputs']
    with pytest.raises(ValueError, match='policy'):
        execution.publish(directory, 'Changed zero policy', selection, False)
    return directory, submitted['plan_id'], source


def test_explicit_authority_required_and_duplicate_start_reuses_result(prepared, monkeypatch):
    directory, identity, _ = prepared
    with pytest.raises(PermissionError):
        execution.execute(directory, identity, approved=False, start=True)
    assert not list(directory.glob('execution-*'))
    record = execution.execute(directory, identity, approved=True, start=True)
    assert record['result']['valid_count'] == 3
    assert record['result']['median'] == 4
    assert record['result']['maximum_dates'] == ['2025-01-06','2025-01-07']
    assert execution.review(directory)['passed']
    monkeypatch.setattr(execution.library_metadata, '_build_catalogue',
        lambda: pytest.fail('duplicate start must not reread source'))
    assert execution.execute(directory, identity, approved=True, start=True) == record


def test_normal_endpoint_delivers_once_after_local_verification(prepared, monkeypatch):
    from fastapi.testclient import TestClient
    from app.research_lab import single_agent_web as web
    directory, identity, _ = prepared
    monkeypatch.setattr(web, 'ROOT', directory.parent)
    calls = []
    def agent(path, *, event):
        calls.append(event)
        proof = execution.review(path)
        assert proof['passed']
        (path / 'current.json').write_text(json.dumps(
            dict(answer='Reviewed', delivered_execution=proof['binding'])))
        return 'Reviewed'
    monkeypatch.setattr(web, 'run', agent)
    client = TestClient(web.app)
    body = dict(plan_id=identity, approved=True, start=True)
    first = client.post('/research/session/execute', json=body)
    second = client.post('/research/session/execute', json=body)
    assert first.status_code == second.status_code == 200
    assert first.json() == second.json()
    assert len(calls) == 1


def test_completed_execution_can_finish_missing_review_without_recalculation(prepared, monkeypatch):
    from fastapi.testclient import TestClient
    from app.research_lab import single_agent_web as web
    directory, identity, _ = prepared
    execution.execute(directory, identity, approved=True, start=True)
    path = directory / ('execution-' + identity + '.json')
    before = path.read_bytes(), path.stat().st_mtime_ns
    monkeypatch.setattr(web, 'ROOT', directory.parent)
    monkeypatch.setattr(web, 'run', lambda directory, **kwargs: execution.review(directory))
    client = TestClient(web.app)
    response = client.post('/research/session/execute',
        json=dict(plan_id=identity,approved=True,start=True))
    assert response.status_code == 200
    assert (path.read_bytes(),path.stat().st_mtime_ns) == before
    assert (directory / ('review-' + identity + '.json')).exists()


def test_changed_plan_or_source_requires_review(prepared):
    directory, identity, source = prepared
    source['version'] = 'changed'
    with pytest.raises(ValueError, match='Source version'):
        execution.execute(directory, identity, approved=True, start=True)
    plan = json.loads((directory / 'plan.json').read_text(encoding='utf-8'))
    plan['zero_is_valid'] = False
    (directory / 'plan.json').write_text(json.dumps(plan))
    with pytest.raises(ValueError, match='Plan changed'):
        execution.execute(directory, identity, approved=True, start=True)


def test_review_reuses_success_but_rejects_changed_input_and_revoked_access(prepared, monkeypatch):
    import pandas as pd
    directory, identity, _ = prepared
    execution.execute(directory, identity, approved=True, start=True)
    assert execution.review(directory)['passed']
    original = pd.DataFrame
    monkeypatch.setattr(pd, 'DataFrame', lambda *a, **k: pytest.fail('must reuse successful review'))
    assert execution.review(directory)['reused']
    with monkeypatch.context() as denied:
        denied.setattr(execution.library_metadata, '_source_root',
                       lambda: (_ for _ in ()).throw(PermissionError('revoked')))
        with pytest.raises(PermissionError):
            execution.review(directory)
    monkeypatch.setattr(pd, 'DataFrame', original)
    path = directory / ('observations-' + identity + '.json')
    path.write_text('[]')
    with pytest.raises(ValueError, match='observations changed'):
        execution.review(directory)


def test_changed_result_failure_and_verifier_cannot_reuse_proof(prepared, monkeypatch, tmp_path):
    directory, identity, _ = prepared
    verifier = tmp_path / 'verifier.py'
    verifier.write_text('version one')
    monkeypatch.setattr(execution, '__file__', str(verifier))
    execution.execute(directory, identity, approved=True, start=True)
    assert execution.review(directory)['passed']
    verifier.write_text('version two')
    assert execution.current_review(directory) is None
    assert execution.review(directory)['passed']
    path = directory / ('execution-' + identity + '.json')
    result = json.loads(path.read_text())
    result['result']['median'] = 999
    path.write_text(json.dumps(result))
    assert execution.current_review(directory) is None
    failed = execution.review(directory)
    assert failed['passed'] is False
    assert execution.current_review(directory) is None
    assert 'reused' not in execution.review(directory)


def test_existing_stale_proof_is_returned_to_original_agent(prepared, monkeypatch):
    from fastapi.testclient import TestClient
    from app.research_lab import single_agent_web as web
    directory, identity, _ = prepared
    execution.execute(directory, identity, approved=True, start=True)
    proof = execution.review(directory)
    proof['binding'] = 'obsolete'
    (directory / ('review-' + identity + '.json')).write_text(json.dumps(proof))
    monkeypatch.setattr(web, 'ROOT', directory.parent)
    calls = []
    def resume(directory, *, event):
        calls.append(event)
        assert execution.review(directory)['passed']
    monkeypatch.setattr(web, 'run', resume)
    response = TestClient(web.app).post('/research/session/execute',
        json=dict(plan_id=identity, approved=True, start=True))
    assert response.status_code == 200
    assert len(calls) == 1
