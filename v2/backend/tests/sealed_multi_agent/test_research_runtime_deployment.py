"""Deployment admission checks use synthetic state and never send model requests."""
import json
from contextlib import nullcontext
from types import SimpleNamespace
from pathlib import Path
import subprocess
import sys
from threading import Event

import pytest

from app.research_lab import runtime
from app.api import research_team_worker as worker


@pytest.fixture(autouse=True)
def clear_runtime_cache():
    admission = runtime.require_runtime
    admission.cache_clear()
    yield
    admission.cache_clear()


def test_missing_sdk_is_explicit_deployment_failure(monkeypatch):
    def missing(name):
        raise runtime.metadata.PackageNotFoundError(name)
    monkeypatch.setattr(runtime.metadata, 'version', missing)
    with pytest.raises(runtime.ResearchRuntimeUnavailable, match='before claim/send'):
        runtime.require_runtime()


@pytest.mark.parametrize('entry', ['consume_one', '_consume_job', '_maintain', 'run_team_worker', 'enqueue', '_advance', '_maintain_journals'])
def test_direct_worker_entries_stop_before_storage_claim_or_send(entry, monkeypatch, tmp_path):
    def blocked():
        raise runtime.ResearchRuntimeUnavailable('SDK missing')
    def forbidden(*args, **kwargs):
        pytest.fail('Storage/claim/executor reached before SDK admission')
    monkeypatch.setattr(worker, 'require_runtime', blocked)
    for name in ('_rows', '_consumer_lock', 'ThreadPoolExecutor'):
        monkeypatch.setattr(worker, name, forbidden)
    args = {'consume_one': (tmp_path,), '_consume_job': (tmp_path, 'synthetic'),
            '_maintain': (tmp_path,), 'run_team_worker': (tmp_path, None, Event()),
            'enqueue': (tmp_path, 'synthetic', 'version', forbidden), '_advance': (tmp_path, {}),
            '_maintain_journals': (tmp_path, forbidden)}
    with pytest.raises(runtime.ResearchRuntimeUnavailable, match='SDK missing'):
        getattr(worker, entry)(*args[entry])
    assert list(tmp_path.iterdir()) == []


def test_installed_sdk_and_isolated_worker_share_interpreter_and_pydantic(monkeypatch):
    monkeypatch.setenv('LANGSMITH_TRACING', 'true')
    monkeypatch.setenv('LANGCHAIN_TRACING_V2', 'true')
    parent = runtime.require_runtime()
    child = json.loads(subprocess.check_output([sys.executable, '-I', '-B', '-c',
        'import json,sys,pydantic;print(json.dumps(dict(executable=sys.executable,pydantic=pydantic.__version__,prefix=sys.prefix,file=pydantic.__file__)))'], text=True))
    assert child['executable'] == parent['executable'] == sys.executable
    assert child['pydantic'] == parent['pydantic'] == '2.13.4'
    assert Path(child['file']).is_relative_to(Path(sys.prefix))
    assert Path(sys.prefix).name == '.venv'
    assert runtime.os.environ['LANGSMITH_TRACING'] == 'false'
    assert runtime.os.environ['LANGCHAIN_TRACING_V2'] == 'false'


def test_unified_app_construction_does_not_require_research_sdk(monkeypatch):
    def blocked():
        pytest.fail('App construction must remain usable by existing news host')
    monkeypatch.setattr(worker, 'require_runtime', blocked)
    from app.main import create_app
    assert create_app().title == 'Serendipity V2 API'


@pytest.mark.parametrize('entry', ['_call', 'resume_reserved_owner'])
def test_direct_paid_team_transport_cannot_bypass_sdk_admission(entry, monkeypatch):
    from app.api import research_role_transport as transport
    def blocked():
        raise runtime.ResearchRuntimeUnavailable('SDK missing')
    monkeypatch.setattr(runtime, 'require_runtime', blocked)
    provider = object.__new__(transport._Provider)
    provider.root, provider.project, provider.chain = 'synthetic', 'synthetic', 'synthetic'
    provider._projected = lambda *args: {}
    provider._messages = lambda *args: []
    provider._slot_ticket = lambda *args: 'synthetic'
    monkeypatch.setattr(transport, '_known_reply', lambda *args, **kwargs: None)
    monkeypatch.setattr(transport.dialogue, 'connection', lambda *args: nullcontext(
        SimpleNamespace(execute=lambda *args: SimpleNamespace(fetchone=lambda: None))))
    with pytest.raises(runtime.ResearchRuntimeUnavailable, match='SDK missing'):
        if entry == '_call':
            provider._call('owner_work', {})
        else:
            provider.resume_reserved_owner({}, 'synthetic', grant_id='synthetic', reviewed_wire_hash='synthetic')


def test_frozen_paid_receipt_remains_readable_without_sdk(monkeypatch):
    from app.api import research_role_transport as transport
    def blocked():
        pytest.fail('Known receipts must not depend on SDK deployment')
    monkeypatch.setattr(runtime, 'require_runtime', blocked)
    provider = object.__new__(transport._Provider)
    provider.root, provider.project, provider.chain = 'synthetic', 'synthetic', 'synthetic'
    provider._projected = lambda *args: {}
    provider._messages = lambda *args: []
    provider._slot_ticket = lambda *args: 'synthetic'
    frozen = {'actual_paid_receipt': 'already returned'}
    monkeypatch.setattr(transport, '_known_reply', lambda *args, **kwargs: frozen)
    assert provider._call('owner_work', {}) is frozen

def test_unknown_paid_receipt_stays_pending_without_sdk(monkeypatch):
    from app.api import research_role_transport as transport
    def blocked():
        pytest.fail('Unknown original receipt must remain reconcilable without SDK')
    monkeypatch.setattr(runtime, 'require_runtime', blocked)
    provider = object.__new__(transport._Provider)
    provider.root, provider.project, provider.chain = 'synthetic', 'synthetic', 'synthetic'
    provider._projected = lambda *args: {}
    provider._messages = lambda *args: []
    provider._slot_ticket = lambda *args: 'synthetic'
    monkeypatch.setattr(transport, '_known_reply', lambda *args, **kwargs: None)
    cursor = SimpleNamespace(fetchone=lambda: True, fetchall=lambda: [(json.dumps({'status':'unknown'}), 'original')])
    monkeypatch.setattr(transport.dialogue, 'connection', lambda *args: nullcontext(
        SimpleNamespace(execute=lambda *args: cursor)))
    with pytest.raises(transport.research_team_round.RoleReceiptPending, match='original paid outcome unknown'):
        provider._call('owner_work', {})

def test_worker_python_sets_venv_marker_without_trusting_input():
    from app.research_lab.execution import worker_python
    environment = {'__PYVENV_LAUNCHER__': 'untrusted', 'TEMP': 'owned'}
    executable, child_environment = worker_python(environment)
    assert executable == sys._base_executable
    assert child_environment['__PYVENV_LAUNCHER__'] == sys.executable
    assert child_environment['TEMP'] == 'owned'
    assert 'PYTHONPATH' not in child_environment
    assert environment['__PYVENV_LAUNCHER__'] == 'untrusted'
