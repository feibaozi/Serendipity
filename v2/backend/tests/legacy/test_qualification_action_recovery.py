"""Original-action recovery with independent synthetic library data; no model sends."""
import json
import os
from pathlib import Path
import subprocess
import sys

import pytest

from app.research_lab import library_qualification as q
from app.research_lab.execution import digest
from app.research_lab.planning import seal
from test_library_qualification import library, env, metadata


class Interrupted(BaseException):
    pass


def action(scope, turn=0):
    return dict(action_id=seal(['fixture-original-request', scope, turn]), project=scope['project'],
        task_id='qualification-task', review_version=scope['review_version'],
        request_binding=scope['work_binding'], chain=scope['chain'], turn=turn)


@pytest.mark.parametrize('point', ['manifest_before', 'manifest_after', 'snapshot_after', 'original_after'])
def test_committed_manifest_recovers_without_decoding_again(library, monkeypatch, point):
    e, _, _, intent, scope = library
    context = action(scope)
    manifest, staged = q._action_paths(e.ws.root, context)
    calls = []
    scan, write, replace = q._scan_file, q._write, q.os.replace
    def counted(*args, **kwargs):
        calls.append(1)
        return scan(*args, **kwargs)
    def fault_write(path, value):
        if path == manifest and point == 'manifest_before':
            raise Interrupted()
        write(path, value)
        if path == manifest and point == 'manifest_after':
            raise Interrupted()
        if path.parent == q._directory(e.ws.root) and len(path.stem) == 64 and point == 'original_after':
            raise Interrupted()
    def fault_replace(source, target):
        replace(source, target)
        if Path(source) == staged and point == 'snapshot_after':
            raise Interrupted()
    monkeypatch.setattr(q, '_scan_file', counted)
    monkeypatch.setattr(q, '_write', fault_write)
    monkeypatch.setattr(q.os, 'replace', fault_replace)
    with pytest.raises(Interrupted):
        q.qualify(e.ws.root, intent, scope, action=context)
    assert len(calls) == 1
    expected = json.loads(manifest.read_text())['record'] if manifest.exists() else None
    monkeypatch.setattr(q, '_write', write)
    monkeypatch.setattr(q.os, 'replace', replace)
    result = q.qualify(e.ws.root, intent, scope, action=context)
    assert len(calls) == (2 if point == 'manifest_before' else 1)
    record = q.verify(e.ws.root, result, scope)
    if expected:
        assert record == expected and result == expected['result']
    snapshot = q._directory(e.ws.root) / (result['qualification_id'] + '.parquet')
    assert digest(snapshot) == record['snapshot_sha256']
    assert not staged.exists()
    assert q.qualify(e.ws.root, intent, scope, action=context) == result
    assert len(calls) == (2 if point == 'manifest_before' else 1)


@pytest.mark.parametrize('change', ['task', 'intent', 'manifest', 'source', 'candidate_permission',
                                   'project_permission', 'snapshot', 'original', 'missing_snapshot'])
def test_recovery_rechecks_identity_and_current_access(library, monkeypatch, change):
    e, source, source_path, intent, scope = library
    context = action(scope)
    result = q.qualify(e.ws.root, intent, scope, action=context)
    manifest, _ = q._action_paths(e.ws.root, context)
    base = q._directory(e.ws.root)
    if change == 'task':
        context = dict(context, task_id='another-task')
    elif change == 'intent':
        intent = dict(intent, symbols=['Y'])
    elif change == 'manifest':
        doc = json.loads(manifest.read_text())
        doc['record']['result']['matching_rows'] += 1
        q._write(manifest, doc)
    elif change == 'source':
        source_path.write_bytes(source_path.read_bytes() + b'changed')
    elif change == 'candidate_permission':
        q.admit(e.ws.root, source, denied_candidates=[intent['candidate_id']])
    elif change == 'project_permission':
        def denied(*args):
            raise PermissionError('current project authorization unavailable')
        monkeypatch.setattr(q, '_gate', denied)
    elif change == 'snapshot':
        (base / (result['qualification_id'] + '.parquet')).write_bytes(b'changed')
    elif change == 'original':
        q._write(base / (result['qualification_id'] + '.json'), {})
    else:
        (base / (result['qualification_id'] + '.parquet')).unlink()
    def no_scan(*args, **kwargs):
        raise AssertionError('committed qualification must not scan')
    monkeypatch.setattr(q, '_scan_file', no_scan)
    with pytest.raises((ValueError, PermissionError)):
        q.qualify(e.ws.root, intent, scope, action=context)


def test_missing_internal_context_is_rejected(library):
    e, _, _, intent, scope = library
    with pytest.raises(ValueError, match='action context'):
        q.qualify(e.ws.root, intent, scope, action=None)


def test_staged_hardlink_never_changes_source(library):
    e, _, source_path, intent, scope = library
    context = action(scope)
    _, staged = q._action_paths(e.ws.root, context)
    staged.parent.mkdir(parents=True)
    before = source_path.read_bytes()
    staged.hardlink_to(source_path)
    result = q.qualify(e.ws.root, intent, scope, action=context)
    assert source_path.read_bytes() == before
    assert result['matching_rows'] == 2
    assert q.verify(e.ws.root, result, scope)['snapshot_sha256'] == digest(
        q._directory(e.ws.root)/(result['qualification_id']+'.parquet'))


@pytest.mark.parametrize('location', ['base', 'actions', 'staged', 'manifest'])
def test_junction_cannot_redirect_action_writes(library, monkeypatch, location):
    if os.name != 'nt':
        pytest.skip('Windows junction boundary')
    e, source, _, intent, scope = library
    context = action(scope)
    manifest, staged = q._action_paths(e.ws.root, context)
    junction = {'base':q._directory(e.ws.root), 'actions':staged.parent,
                'staged':staged, 'manifest':manifest}[location]
    outside = source.parent / ('outside-' + location)
    outside.mkdir()
    junction.parent.mkdir(parents=True, exist_ok=True)
    created = subprocess.run(['cmd', '/c', 'mklink', '/J', str(junction), str(outside)],
                             capture_output=True, text=True, timeout=10)
    assert created.returncode == 0, created.stderr
    assert not junction.is_symlink() and junction.resolve() == outside.resolve()
    try:
        with pytest.raises(ValueError, match='outside workspace'):
            q.qualify(e.ws.root, intent, scope, action=context)
        assert list(outside.iterdir()) == []
    finally:
        if junction.exists():
            junction.rmdir()


@pytest.mark.parametrize('suffix', ['.parquet', '.json'])
def test_junction_at_published_artifact_is_rejected(library, monkeypatch, suffix):
    if os.name != 'nt':
        pytest.skip('Windows junction boundary')
    e, source, _, intent, scope = library
    context = action(scope)
    result = q.qualify(e.ws.root, intent, scope, action=context)
    junction = q._directory(e.ws.root)/(result['qualification_id']+suffix)
    junction.unlink()
    outside = source.parent / 'outside-published'
    outside.mkdir()
    created = subprocess.run(['cmd', '/c', 'mklink', '/J', str(junction), str(outside)],
                             capture_output=True, text=True, timeout=10)
    assert created.returncode == 0, created.stderr
    def no_scan(*args, **kwargs):
        raise AssertionError('committed qualification must not decode again')
    monkeypatch.setattr(q, '_scan_file', no_scan)
    try:
        with pytest.raises(ValueError, match='outside workspace'):
            q.qualify(e.ws.root, intent, scope, action=context)
        assert list(outside.iterdir()) == []
    finally:
        junction.rmdir()


@pytest.mark.parametrize('point', ['manifest', 'registration'])
def test_actual_process_exit_preserves_committed_artifact(library, monkeypatch, point):
    from app.research_lab import library_metadata
    from test_research_lab_dialogue_u2 import ROUTE
    e, source, _, intent, scope = library
    context = action(scope)
    config = dict(root=str(e.ws.root), source=str(source), index=str(library_metadata.INDEX_PATH),
                  intent=intent, scope=scope, action=context, route=ROUTE, point=point)
    script = '''
import getpass,json,os,sys
from pathlib import Path
from app.research_lab import library_qualification as q,library_metadata as m
from app.research_lab.flow_v2 import ResearchFlowV2
from app.research_lab.planning import ResearchWorkspace
c=json.loads(sys.argv[1]);getpass.getuser=lambda:'fixture-owner'
m.DEFAULT_SOURCE_ROOT=Path(c['source']);m.INDEX_PATH=Path(c['index'])
write=q._write
def crash(path,value):
    write(path,value)
    if path.parent.name=='actions':os._exit(73)
if c['point']=='manifest':q._write=crash
result=q.qualify(c['root'],c['intent'],c['scope'],action=c['action'])
q.register(ResearchFlowV2(ResearchWorkspace(c['root']),c['route']),result,c['scope'])
os._exit(74)
'''
    child_env = dict(os.environ, PYTHONPATH=str(Path(__file__).resolve().parents[1]))
    completed = subprocess.run([sys.executable, '-c', script, json.dumps(config)], env=child_env,
                               cwd=Path(__file__).resolve().parents[1], capture_output=True, text=True, timeout=30)
    assert completed.returncode == (73 if point == 'manifest' else 74), completed.stderr
    def no_scan(*args, **kwargs):
        raise AssertionError('committed child action must not decode again')
    monkeypatch.setattr(q, '_scan_file', no_scan)
    result = q.qualify(e.ws.root, intent, scope, action=context)
    if point == 'registration':
        with e.ws.connection(readonly=True) as db:
            before = {table:[tuple(row) for row in db.execute('SELECT * FROM '+table)]
                      for table in ('flow_sources', 'flow_v2_facts')}
        assert q.register(e.f, result, scope)['dataset_id'] == 'library_dataset_' + result['qualification_id']
        with e.ws.connection(readonly=True) as db:
            assert before == {table:[tuple(row) for row in db.execute('SELECT * FROM '+table)]
                              for table in before}
