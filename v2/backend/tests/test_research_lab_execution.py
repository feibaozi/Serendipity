import json
from pathlib import Path

import pandas as pd
import pytest

from app.research_lab.execution import execute, request_cancel, read_attempt, reuse_receipt
from app.research_lab.reporting import build_bundle
from app.research_lab.execution import digest, write_json, FIXED


def inputs(tmp_path):
    days = pd.bdate_range('2025-01-01', periods=45).strftime('%Y-%m-%d').tolist()
    snapshot = tmp_path / 'input.parquet'
    pd.DataFrame([dict(stock_code='X', trade_date=d, close=100., volume=100., adj_factor=1.) for d in days]).to_parquet(snapshot)
    return snapshot, dict(FIXED,calendar=days,symbols=['X'],availability='unknown; retrospective only')


def test_success_is_atomic_and_reuses_result(tmp_path):
    snapshot, spec = inputs(tmp_path)
    first = execute(snapshot, spec, tmp_path / 'runs')
    assert first['status'] == 'succeeded'
    assert (Path(first['directory']) / 'published/bundle.json').exists()
    assert execute(snapshot, spec, tmp_path / 'runs')['attempt_id'] == first['attempt_id']
    bundle = json.loads((Path(first['directory']) / 'published/bundle.json').read_text(encoding='utf-8'))
    assert bundle['conclusion_type'] == 'insufficient_conditions'
    assert bundle['validation_status'] == 'exploratory'


def test_corrupt_snapshot_fails_without_success_output(tmp_path):
    snapshot, spec = inputs(tmp_path)
    snapshot.write_bytes(b'not parquet')
    attempt = execute(snapshot, spec, tmp_path / 'runs')
    assert attempt['status'] == 'failed' and attempt['error']
    assert not (Path(attempt['directory']) / 'published').exists()


def test_explicit_cancel_is_recorded(tmp_path):
    snapshot, spec = inputs(tmp_path)
    attempt = execute(snapshot, spec, tmp_path / 'runs', cancel_requested=lambda: True)
    assert attempt['status'] == 'cancelled'
    assert not (Path(attempt['directory']) / 'published').exists()


def test_timeout_is_failed_not_negative_science(tmp_path):
    snapshot, spec = inputs(tmp_path)
    attempt = execute(snapshot, spec, tmp_path / 'runs', timeout_seconds=.001)
    assert attempt['status'] == 'failed' and 'timeout' in attempt['error']


def test_unsupported_spec_is_rejected_before_dispatch(tmp_path):
    snapshot, spec = inputs(tmp_path)
    spec['threshold'] = 3
    with pytest.raises(ValueError, match='threshold'):
        execute(snapshot, spec, tmp_path / 'runs')
    assert not (tmp_path / 'runs').exists()


def test_report_rejects_inconsistent_sample_count():
    result = {'sample_count': 5, 'groups': [], 'difference_pct': None, 'interval_pct': None}
    with pytest.raises(ValueError, match='sample'):
        build_bundle(result)


def test_report_does_not_promote_exploration():
    r = {'sample_count': 2, 'groups': [dict(stock_code='X', event=False, n=1, mean_pct=0), dict(stock_code='X', event=True, n=1, mean_pct=3)],
         'difference_pct': 3., 'interval_pct': [2., 4.], 'limitations': []}
    bundle = build_bundle(r)
    assert bundle['conclusion_type'] == 'supporting_evidence'
    assert bundle['validation_status'] == 'exploratory'
    r['interval_pct'] = [-1., 4.]
    assert build_bundle(r)['conclusion_type'] == 'no_stable_pattern'


def test_cancel_unknown_or_finished_does_not_create_work(tmp_path):
    with pytest.raises(FileNotFoundError):
        request_cancel(tmp_path / 'missing')
    assert not (tmp_path / 'missing').exists()
    snapshot, spec = inputs(tmp_path)
    done = execute(snapshot, spec, tmp_path / 'runs')
    with pytest.raises(ValueError, match='terminal'):
        request_cancel(Path(done['directory']))


def test_tampered_published_result_not_reused(tmp_path):
    snapshot, spec = inputs(tmp_path)
    done = execute(snapshot, spec, tmp_path / 'runs')
    (Path(done['directory']) / 'published/bundle.json').write_text('{}')
    with pytest.raises(ValueError, match='integrity'):
        read_attempt(Path(done['directory']))


def test_running_cancel_stops_worker(tmp_path):
    snapshot, spec = inputs(tmp_path)
    count = 0
    def cancel():
        nonlocal count
        count += 1
        return count >= 4
    done = execute(snapshot, spec, tmp_path/'runs', cancel_requested=cancel)
    assert done['status'] == 'cancelled' and done['worker_pid'] > 0
    import psutil
    assert not psutil.pid_exists(done['worker_pid'])


def test_receipt_reuse_never_calls_calculation(tmp_path, monkeypatch):
    from app.research_lab import baseline
    def forbidden(*args, **kwargs): raise AssertionError('calculation must not run')
    monkeypatch.setattr(baseline, 'analyze', forbidden)
    source = tmp_path/'source';source.mkdir()
    frame = pd.DataFrame([dict(stock_code='X', trade_date='2025-01-01', event=False, outcome=0.)])
    frame.to_parquet(source/'samples.parquet')
    result = dict(sample_count=1, groups=[dict(stock_code='X', event=False, n=1, mean_pct=0.)],
                  difference_pct=None, interval_pct=None)
    write_json(source/'result.json', result);write_json(source/'resolved.json', {})
    write_json(source/'manifest.json', dict(status='succeeded', artifacts={p.name:digest(p) for p in source.iterdir()}))
    first = reuse_receipt(source, tmp_path/'runs')
    assert first['status'] == 'succeeded' and first['calculation_calls'] == 0
    assert reuse_receipt(source, tmp_path/'runs') == first
    (source/'result.json').write_text('{}')
    with pytest.raises(ValueError, match='integrity'):reuse_receipt(source, tmp_path/'other')


def test_existing_lock_is_not_stolen(tmp_path):
    snapshot, spec = inputs(tmp_path)
    root=tmp_path/'runs';root.mkdir();(root/'execution.lock').write_text('unknown owner')
    with pytest.raises(FileExistsError):execute(snapshot, spec, root)
    assert (root/'execution.lock').read_text() == 'unknown owner'
