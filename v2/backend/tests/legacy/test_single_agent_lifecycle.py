import json
from app.research_lab import single_agent as agent
from app.research_lab.single_agent_lifecycle import diagnostic, LOADED_VERSION, implementation_version


def test_missing_artifact_returns_once_to_same_agent(tmp_path, monkeypatch):
    monkeypatch.setattr(agent, 'require_runtime', lambda: None)
    monkeypatch.setattr(agent.model_channel, 'configured_route', lambda **kwargs: {'max_output':100, 'model':'deepseek-v4-pro'})
    from langchain_core.messages import AIMessage
    calls = []
    def harness(**kwargs):
        calls.append(kwargs['messages'])
        return {'messages':[AIMessage(content='No more actions')]}
    monkeypatch.setattr(agent.method_harness, 'run', harness)
    (tmp_path / 'synthetic-trial.json').write_text(json.dumps({'checks':{'median':False}}))
    agent.run(tmp_path, 'Question')
    assert len(calls) == 2
    assert 'median' in calls[1][0]['content']
    agent.run(tmp_path)
    assert len(calls) == 3
    (tmp_path / 'synthetic-trial.json').write_text(json.dumps({'checks':{'median':True}}))
    assert diagnostic(tmp_path) is None


def test_runtime_exposes_loaded_version():
    from fastapi.testclient import TestClient
    from app.research_lab.single_agent_web import app
    assert LOADED_VERSION == implementation_version()
    assert TestClient(app).get('/runtime').json()['implementation_version'] == LOADED_VERSION
