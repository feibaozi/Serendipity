from pathlib import Path

import pytest

from app.research_lab import execution
from test_research_lab_execution import inputs


@pytest.mark.parametrize('launch_from', ['project', 'backend'])
def test_worker_directory_is_independent_of_parent(tmp_path, monkeypatch, launch_from):
    backend = Path(execution.__file__).resolve().parents[2]
    project = backend.parent.parent
    monkeypatch.chdir(project if launch_from == 'project' else backend)
    monkeypatch.setenv('PYTHONDONTWRITEBYTECODE', '1')
    snapshot, spec = inputs(tmp_path)
    popen = execution.subprocess.Popen
    launches = []

    def checked_popen(command, **kwargs):
        # Reject the unsafe dispatch before importing the root Streamlit app.
        if 'cwd' not in kwargs or Path(kwargs['cwd']).resolve() != backend:
            raise AssertionError('worker cwd must be the backend root')
        assert command[1:3] == ['-m', 'app.research_lab.worker']
        assert Path(kwargs['env']['PYTHONPATH']).resolve() == backend
        launches.append(dict(parent_cwd=str(Path.cwd()), worker_cwd=str(kwargs['cwd'])))
        return popen(command, **kwargs)

    monkeypatch.setattr(execution.subprocess, 'Popen', checked_popen)
    result = execution.execute(snapshot, spec, tmp_path/'runs')
    assert result['status'] == 'succeeded', result.get('error')
    assert len(launches) == 1
    assert result['model_calls'] == 0
    directory = Path(result['directory'])
    assert execution.read_attempt(directory) == result
    assert (directory/'published/report.html').is_file()
    assert 'ScriptRunContext' not in (directory/'worker.log').read_text(encoding='utf-8')
    assert not (tmp_path/'runs/execution.lock').exists()
