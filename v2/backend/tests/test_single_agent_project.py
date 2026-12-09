"""Opt-in real synthetic Python-project lifecycle; no research model or source DB."""
import io
import json

import pandas as pd
import pytest

from test_method_sandbox_integration import runtime


METHOD = """from pathlib import Path
import pandas as pd
from scipy.stats import trim_mean
from adjustment import OFFSET
def run(inputs, output_dir):
    frame = pd.concat([pd.read_parquet(path) for path in inputs.values()], ignore_index=True)
    row = {name: float(trim_mean(frame[name], 0.1)) + OFFSET
           for name in frame if name.startswith('feature_')}
    row.update(label=frame['label'].iloc[0], large_integer=int(frame['large_integer'].iloc[0]), rows=len(frame))
    pd.DataFrame([row]).to_parquet(Path(output_dir) / 'result.parquet')
"""


@pytest.mark.parametrize('container_gone', [False, True])
def test_missing_workspace_path_is_correctable_but_missing_container_still_fails(container_gone):
    from types import SimpleNamespace
    from docker.errors import NotFound
    from app.research_lab.single_agent_project import tree
    calls = []

    def missing(*args, **kwargs):
        raise NotFound('archive missing')

    def reload():
        calls.append('reload')
        if container_gone:
            raise NotFound('container missing')

    backend = SimpleNamespace(container=SimpleNamespace(get_archive=missing, reload=reload))
    error = NotFound if container_gone else FileNotFoundError
    with pytest.raises(error, match='container missing' if container_gone else '/workspace/checks.py'):
        tree(backend, '/workspace/checks.py')
    assert calls == ['reload']


def test_trial_missing_file_returns_to_agent_as_an_input_error(tmp_path):
    from types import SimpleNamespace
    from app.research_lab.single_agent import research_tools

    def missing(*args):
        raise FileNotFoundError('Workspace path not found: /workspace/checks.py')

    tools = {t.name: t for t in research_tools(tmp_path, SimpleNamespace(trial=missing))}
    result = tools['trial_method'].invoke({'inputs': {'sample': '/workspace/samples/input.parquet'},
                                          'assertions': '/workspace/checks.py'})
    assert result == {'status': 'invalid_request', 'reason': 'Workspace path not found: /workspace/checks.py'}


def test_relative_trial_paths_use_the_native_workspace_directory(runtime, tmp_path):
    from app.research_lab.single_agent_project import Project
    client, image = runtime
    project = Project(tmp_path, client, {'image_id': client.images.get(image).id})
    try:
        project.backend.write('/workspace/method/method.py', '''from pathlib import Path
def run(inputs, output_dir):
    Path(output_dir, 'result.txt').write_text(Path(inputs['sample']).read_text())
''')
        project.backend.write('/workspace/samples/input.txt', 'synthetic value')
        project.backend.write('/workspace/checks.py', "from pathlib import Path\nassert Path(output_dir, 'result.txt').read_text() == 'synthetic value'\n")
        result = project.trial({'sample': 'samples/input.txt'}, 'checks.py')
        assert result['status'] == 'passed' and result['assertions_run']
        assert project.trial({'sample': '/workspace/samples/input.txt'}, '/workspace/checks.py')['reused']
        with pytest.raises(FileNotFoundError, match='/workspace/missing-checks.py'):
            project.trial({'sample': '/workspace/samples/input.txt'}, '/workspace/missing-checks.py')
        for path in ('../outside.txt', '/etc/passwd', 'samples/../../outside.txt'):
            with pytest.raises(ValueError, match='workspace'):
                project.trial({'sample': path})
    finally:
        project.dispose()


def test_real_project_wide_trial_cache_revision_and_same_workspace(runtime, tmp_path, monkeypatch):
    from app.research_lab import single_agent_project as projects
    monkeypatch.setattr(projects.shared, 'ROOT', tmp_path / 'shared')
    client, image = runtime
    environment = {'image_id': client.images.get(image).id}
    project = projects.Project(tmp_path, client, environment)
    try:
        assert project.backend.write('/workspace/method/method.py', METHOD).error is None
        assert project.backend.write('/workspace/method/adjustment.py', 'OFFSET = 0\n').error is None
        generator = """from pathlib import Path
import pandas as pd
for i in range(5):
    frame = pd.DataFrame({f'feature_{j}': range(300) for j in range(24)})
    frame['label'] = '\\u4e2d\\u6587 / label ()'
    frame['large_integer'] = 2**60 + 3
    frame.to_parquet(f'/workspace/samples/{i}.parquet')
"""
        assert project.backend.write('/workspace/generate.py', generator).error is None
        assert project.backend.execute('python /workspace/generate.py').exit_code == 0
        assertions = """import pandas as pd
from pathlib import Path
frame = pd.read_parquet(Path(output_dir) / 'result.parquet')
assert frame.shape == (1, 27)
assert frame['rows'].iloc[0] == 1500
assert frame['feature_0'].iloc[0] == 149.5
assert int(frame['large_integer'].iloc[0]) == 2**60 + 3
"""
        assert project.backend.write('/workspace/assertions.py', assertions).error is None
        inputs = {f'table-{i}': f'/workspace/samples/{i}.parquet' for i in range(5)}
        creates = []
        original = projects.DockerSandbox

        def counted(*args, **kwargs):
            creates.append(1)
            return original(*args, **kwargs)

        monkeypatch.setattr(projects, 'DockerSandbox', counted)
        first = project.trial(inputs, '/workspace/assertions.py')
        assert first['status'] == 'passed', first
        assert first['executed'] and not first['formal_execution_authorized']
        assert project.trial(inputs, '/workspace/assertions.py')['reused']
        assert len(creates) == 1  # Identical successful trial does not compute again.
        assert project.current_trial()['response']['status'] == 'passed'
        actual = project.backend.download_files(['/workspace/trial-output/result.parquet'])[0]
        frame = pd.read_parquet(io.BytesIO(actual.content))
        assert frame['label'].iloc[0] == '\u4e2d\u6587 / label ()'
        assert int(frame['large_integer'].iloc[0]) == 2**60 + 3

        assert project.backend.edit('/workspace/method/adjustment.py', 'OFFSET = 0', 'OFFSET = 1').error is None
        assert project.current_trial() is None
        failed = project.trial(inputs, '/workspace/assertions.py')
        assert failed['status'] == 'failed' and 'AssertionError' in failed['stdout']
        assert project.current_trial() is None
        assert project.backend.edit('/workspace/assertions.py', '== 149.5', '== 150.5').error is None
        assert project.trial(inputs, '/workspace/assertions.py')['status'] == 'passed'

        same = projects.Project(tmp_path, client, environment)
        assert same.backend.id == project.backend.id
        assert same.current_trial()['response']['status'] == 'passed'
        assert 'method.py' in same.current_method()['files']
        assert json.loads((tmp_path / 'workspace.json').read_text(encoding='utf-8'))['container_id'] == project.backend.id
    finally:
        project.dispose()


def test_trial_returns_import_failure_without_losing_the_real_diagnostic(runtime, tmp_path):
    from app.research_lab.single_agent_project import Project
    client, image = runtime
    project = Project(tmp_path, client, {'image_id': client.images.get(image).id})
    try:
        project.backend.write('/workspace/method/method.py',
                              'import deliberately_missing_synthetic_dependency\n')
        project.backend.write('/workspace/samples/input.json', '{}')
        result = project.trial({'sample': '/workspace/samples/input.json'})
        assert result['status'] == 'failed'
        assert 'ModuleNotFoundError' in result['stdout']
        assert project.current_trial() is None
    finally:
        project.dispose()
