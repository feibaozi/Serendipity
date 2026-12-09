"""Normal Agent/HTTP entries, fixed provider, real Docker and synthetic fixture."""
import json
import os

import pyarrow as pa
import pyarrow.parquet as pq
import pytest
from fastapi.testclient import TestClient

from app.research_lab import single_agent as agent, single_agent_dataset as data, single_agent_web as web, single_agent_shared as shared
from app.research_lab.single_agent_project import Project, environment
from app.research_lab.method_sandbox import connect_local_engine


def test_normal_agent_entry_repairs_trials_submits_and_delivers_private_files(tmp_path, monkeypatch):
    if not os.environ.get('SERENDIPITY_SANDBOX_TEST_IMAGE'): pytest.skip('Explicit real runtime required')
    monkeypatch.setattr(shared, 'ROOT', tmp_path / 'shared')
    root = tmp_path / 'source'
    root.mkdir()
    source = root / 'data.parquet'
    pq.write_table(pa.table({'code': ['X', 'Y'], 'day': ['2026-01-02'] * 2, 'value': [777777123, 777777125]}), source)
    item = dict(candidate_id='library_' + 'b' * 64, dataset_folder='.', fields=[],
        partitions=[dict(partition=source.name, bytes=source.stat().st_size)])
    monkeypatch.setattr(data.library_metadata, '_source_root', lambda: root)
    monkeypatch.setattr(data.library_metadata, '_build_catalogue', lambda: ({'version': 'fixture'}, [item]))
    monkeypatch.setattr(agent, 'require_runtime', lambda: None)
    monkeypatch.setattr(agent.model_channel, 'configured_route', lambda **kw: dict(model='deepseek-flash', max_output=2000))
    directory = tmp_path / 'sessions' / 'fixture'
    monkeypatch.setattr(web, 'ROOT', directory.parent)
    method = '''from pathlib import Path
import pandas as pd
def run(inputs, output_dir):
    frame = pd.read_parquet(inputs['sample'])
    assert len(frame) == 999
    frame.to_parquet(Path(output_dir) / 'result.parquet', index=False)
'''
    selection = dict(candidate_id=item['candidate_id'], symbol_field='code', date_field='day',
        start='2026-01-01', end='2026-01-31', columns={'value': 'value'})
    packets = []
    prepared_handle = None

    def send(route, packet, output, *, before_send, **kwargs):
        nonlocal prepared_handle
        before_send()
        packets.append(packet)
        turn = len(packets)
        if turn <= 10:
            assert '777777123' not in json.dumps(packet) and '777777125' not in json.dumps(packet)
        names = {t['function']['name'] for t in packet['tools']}
        assert 'execute' in names and 'save_method' not in names and 'task' not in names
        assert len(json.dumps(packet['tools'], ensure_ascii=False)) < 12000
        if 1 < turn <= 9:
            assert [m['reasoning_content'] for m in packet['messages'] if m.get('reasoning_content')] == [
                f'original thinking {n}' for n in range(1, turn)]
        actions = [
            ('write_file', dict(file_path='/workspace/method/method.py', content=method)),
            ('execute', dict(command="python -c \"import pandas as p; p.DataFrame({'code':['S'],'day':['2026-01-02'],'value':[3]}).to_parquet('/workspace/samples/input.parquet')\"")),
            ('trial_method', dict(inputs={'sample': '/workspace/samples/input.parquet'})),
            ('edit_file', dict(file_path='/workspace/method/method.py', old_string='assert len(frame) == 999', new_string='assert len(frame) >= 1')),
            ('trial_method', dict(inputs={'sample': '/workspace/samples/input.parquet'})),
            ('prepare_dataset', dict(inputs={'sample': selection})),
        ]
        if turn <= len(actions): name, args = actions[turn - 1]
        elif turn == 7:
            prepared = json.loads(packet['messages'][-1]['content'])
            assert 'paths' not in prepared
            prepared_handle = prepared['dataset_handle']
            assert not list((directory / 'datasets').glob('*-files'))
            name, args = 'execute', dict(command="python -c \"from pathlib import Path; assert not Path('/inputs').exists(); assert list(Path('/workspace').rglob('*.parquet')); print('No real input mount')\"")
        elif turn == 8:
            assert 'No real input mount' in packet['messages'][-1]['content']
            name, args = 'submit_plan', dict(dataset_handle=prepared_handle, research_purpose='Fixture identity', limitations=['fixture only'])
        elif turn == 10:
            plan = json.loads((directory / 'plan.json').read_text(encoding='utf-8'))
            name, args = 'execute', dict(command="python -c \"import pandas as p; print(p.read_parquet('/results/" + plan['plan_id'] + "/result.parquet').to_string())\"")
        elif turn == 11:
            assert '777777123' in packet['messages'][-1]['content']
            name, args = 'review_execution', {}
        else:
            return dict(provider_message={'reasoning_content': f'original thinking {turn}'},
                        content='Fixture delivered' if turn > 9 else 'Plan ready', tool_calls=[])
        content = {8: 'Complete plan explanation before tool.', 11: 'Complete review explanation before tool.'}.get(turn, '')
        return dict(provider_message={'reasoning_content': f'original thinking {turn}'}, content=content,
            tool_calls=[dict(id=f'call-{turn}', type='function', function=dict(name=name, arguments=json.dumps(args)))])

    monkeypatch.setattr(agent.model_channel, 'send_once', send)
    try:
        assert agent.run(directory, 'Synthetic engineering fixture') == 'Complete plan explanation before tool.\n\nPlan ready'
        assert len(packets) == 9
        assert 'AssertionError' in json.dumps(packets[3])
        plan = json.loads((directory / 'plan.json').read_text(encoding='utf-8'))
        with TestClient(web.app) as browser:
            assert browser.post('/research/fixture/execute', json={'plan_id': plan['plan_id'], 'approved': False, 'start': True}).status_code == 403
            assert not list(directory.glob('execution-*.json'))
            assert not list((directory / 'datasets').glob('*-files'))
            response = browser.post('/research/fixture/execute', json={'plan_id': plan['plan_id'], 'approved': True, 'start': True})
            assert response.status_code == 200, response.text
            assert len(packets) == 12
            page = browser.get('/research/fixture')
            assert page.status_code == 200 and '777777123' in page.text and 'Fixture delivered' in page.text
            assert '777777125' in page.text and 'Complete review explanation before tool.' in page.text
            assert 'Complete plan explanation before tool.' not in page.text
            assert 'original thinking' not in page.text
            download = browser.get('/research/fixture/artifacts/result.parquet')
            assert download.status_code == 200 and download.headers['content-type'] == 'application/octet-stream'
            assert 'attachment' in download.headers['content-disposition']
            assert browser.post('/research/fixture/execute', json={'plan_id': plan['plan_id'], 'approved': True, 'start': True}).status_code == 200
            assert len(packets) == 12
    finally:
        if (directory / 'workspace.json').exists():
            client = connect_local_engine()
            try: Project(directory, client, environment()).dispose()
            finally: client.close()
