import json
from fastapi.testclient import TestClient
from langchain_core.messages import SystemMessage
from app.research_lab import single_agent_state as state, single_agent_web as web
from app.research_lab.single_agent_context import CurrentWork


def test_preapproval_and_incomplete_execution_never_claim_review_or_delivery(tmp_path, monkeypatch):
    assert state.current_state(tmp_path)['phase'] == 'research'
    identity = 'b' * 64
    (tmp_path / 'plan.json').write_text(json.dumps({'plan_id': identity}))
    assert state.current_state(tmp_path)['phase'] == 'awaiting_approval'
    def unexpected_review(directory):
        raise AssertionError('unfinished execution must not be treated as reviewable')
    monkeypatch.setattr(state, 'current_review', unexpected_review)
    for phase in ('running', 'failed'):
        (tmp_path / ('execution-' + identity + '.json')).write_text(
            json.dumps(dict(state=phase, approved=True, start=True)))
        current = state.current_state(tmp_path)
        assert current['phase'] == phase
        assert not current['reviewed'] and not current['delivered']


def test_reviewed_execution_still_needs_delivery_and_duplicate_is_idle(tmp_path, monkeypatch):
    directory = tmp_path / 'isolated'
    directory.mkdir()
    identity = 'a' * 64
    proof = dict(binding='verified-input', checks={'median': True},
                 passed=True, calendar_verified=False)
    (directory / 'plan.json').write_text(json.dumps({'plan_id': identity}))
    (directory / ('execution-' + identity + '.json')).write_text(
        json.dumps(dict(state='succeeded', plan_id=identity)))
    (directory / 'current.json').write_text(json.dumps(dict(answer='等待批准')))
    monkeypatch.setattr(state, 'current_review', lambda path: proof)
    work = CurrentWork(directory)
    work.receive('原始题目')
    work.event = 'execution_completed'
    assert state.current_state(directory)['phase'] == 'awaiting_delivery'
    packet = work.select([SystemMessage(content='principles')])
    assert '等待批准' not in packet[1].content
    assert 'awaiting_delivery' in packet[1].content
    assert packet[-1].type == 'system'
    assert 'execution_completed' in packet[-1].content
    assert all('execution_completed' not in message.content
               for message in work.select([SystemMessage(content='principles')]))
    monkeypatch.setattr(web, 'ROOT', tmp_path)
    executions = []
    monkeypatch.setattr(web.single_agent_execution, 'execute',
        lambda *a, **kw: executions.append(kw) or {'state': 'succeeded'})
    calls = []
    def deliver(path, *, event):
        calls.append(event)
        (path / 'current.json').write_text(json.dumps(dict(
            answer='交付', delivered_execution=proof['binding'])))
    monkeypatch.setattr(web, 'run', deliver)
    client = TestClient(web.app)
    body = dict(plan_id=identity, approved=True, start=True)
    assert client.post('/research/isolated/execute', json=body).status_code == 200
    assert state.current_state(directory)['delivered']
    assert client.post('/research/isolated/execute', json=body).status_code == 200
    assert calls == ['execution_completed']
    assert work.value['request'] == '原始题目'
    proof['binding'] = 'new-proof'
    assert state.current_state(directory)['phase'] == 'awaiting_delivery'
    monkeypatch.setattr(state, 'current_review', lambda path: None)
    assert state.current_state(directory)['phase'] == 'awaiting_review'
