"""Real containers with engineering fixture data; not research authorization."""
import json
import os
from pathlib import Path

import pyarrow as pa
import pyarrow.parquet as pq
import pytest

from app.research_lab import single_agent_dataset as data, single_agent_execution as execution
from app.research_lab.single_agent_project import Project
from app.research_lab.method_sandbox import connect_local_engine


@pytest.fixture
def project(tmp_path):
    image = os.environ.get('SERENDIPITY_SANDBOX_TEST_IMAGE')
    if not image: pytest.skip('Real container image must be supplied explicitly')
    client = connect_local_engine()
    value = Project(tmp_path / 'session', client, {'image_id': client.images.get(image).id})
    try: yield value
    finally:
        value.dispose()
        client.close()


def test_trial_plan_private_execution_review_and_repeat_without_recompute(project, tmp_path, monkeypatch):
    root = tmp_path / 'source'
    root.mkdir()
    source = root / 'rows.parquet'
    pq.write_table(pa.table({'code': ['X', 'X'], 'day': ['2026-01-02', '2026-01-03'],
                            'value': [2**60 + 3, 2**60 + 5]}), source)
    source_before = source.read_bytes(), source.stat().st_mtime_ns
    item = dict(candidate_id='library_' + 'f' * 64, dataset_folder='.', fields=[],
                partitions=[dict(partition=source.name, bytes=source.stat().st_size)])
    monkeypatch.setattr(data.library_metadata, '_source_root', lambda: root)
    monkeypatch.setattr(data.library_metadata, '_build_catalogue', lambda: ({'version': 'fixture'}, [item]))
    directory = project.directory
    backend = project.backend
    backend.write('/workspace/method/method.py', '''from pathlib import Path
import pandas as pd
def run(inputs, output_dir):
    value = pd.read_parquet(inputs['sample'])
    assert not Path('/inputs').exists() or Path('/inputs').is_dir()
    if Path('/inputs').is_dir():
        try:
            Path('/inputs/not-writable.txt').write_text('must fail')
        except OSError as error:
            assert error.errno == 30
        else:
            raise AssertionError('Private input copy was writable')
    value.to_parquet(Path(output_dir) / 'result.parquet', index=False)
    print(value.to_string())
''')
    backend.execute("python -c \"import pandas as p; p.DataFrame({'code':['S'],'day':['2026-01-02'],'value':[7]}).to_parquet('/workspace/samples/a.parquet')\"")
    assert project.trial({'sample': '/workspace/samples/a.parquet'})['status'] == 'passed'
    prepared = data.prepare(directory, {'sample': dict(candidate_id=item['candidate_id'], symbol_field='code',
        date_field='day', symbols=['X'], start='2026-01-01', end='2026-01-31', columns={'value': 'value'})})
    plan = execution.publish(directory, project, prepared['dataset_handle'], 'Fixture identity', ['fixture only'])
    with pytest.raises(PermissionError):
        execution.execute(directory, plan['plan_id'], approved=False, start=True)
    assert not (directory / 'datasets' / (prepared['dataset_handle'] + '-files')).exists()
    result = execution.execute(directory, plan['plan_id'], approved=True, start=True, client=project.client)
    assert result['state'] == 'succeeded'
    assert str(2**60 + 3) not in json.dumps(result)
    output = directory / 'outputs' / plan['plan_id'] / 'result.parquet'
    assert pq.read_table(output)['value'].to_pylist() == [2**60 + 3, 2**60 + 5]
    proof = execution.review(directory)
    assert proof['passed'] and execution.review(directory)['reused']
    monkeypatch.setattr(data, 'materialize', lambda *a, **k: pytest.fail('successful execution must not recompute'))
    assert execution.execute(directory, plan['plan_id'], approved=True, start=True, client=project.client) == result
    assert source_before == (source.read_bytes(), source.stat().st_mtime_ns)
    assert str(2**60 + 3) in (directory / ('execution-log-' + plan['plan_id'] + '.txt')).read_text(encoding='utf-8')
    assert backend.execute('test ! -e /inputs && test -d /results && test -d /context').exit_code == 0
    assert backend.execute('touch /inputs/not-writable').exit_code != 0
    assert backend.execute('touch /results/not-writable').exit_code != 0
    backend.edit('/workspace/method/method.py', 'import pandas as pd', 'import pandas as pd\n# new code')
    project.sync()
    assert not execution.plan_current(directory, execution.read_plan(directory))
