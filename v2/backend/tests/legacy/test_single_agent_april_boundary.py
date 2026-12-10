"""Offline SDK/HTTP exercise using copies of the existing April artifacts."""
import json
import shutil
from pathlib import Path
from fastapi.testclient import TestClient
from app.research_lab import single_agent as agent, single_agent_web as web
from app.research_lab.single_agent_state import current_state


def test_april_copy_normal_transport_boundary(tmp_path, monkeypatch):
    source = agent.ROOT / 'pab-turnover-april-01'
    plan = json.loads((source / 'plan.json').read_text(encoding='utf-8'))
    identity = plan['plan_id']
    directory = tmp_path / 'april-copy'
    directory.mkdir()
    paths = [source / 'plan.json', *[source / (prefix + identity + '.json')
             for prefix in ('execution-', 'observations-', 'review-')]]
    before = {path.name: path.read_bytes() for path in paths}
    for path in paths:
        shutil.copy2(path, directory / path.name)
    # This is a fixed proof fixture under the current verifier, not a fresh research review.
    from app.research_lab.single_agent_execution import review_inputs
    proof_path = directory / ('review-' + identity + '.json')
    proof = json.loads(proof_path.read_text(encoding='utf-8'))
    proof['binding'] = review_inputs(directory)[3]
    proof_path.write_text(json.dumps(proof), encoding='utf-8')
    (directory / 'current.json').write_text(json.dumps({'answer': '等待批准'}))
    work = agent.CurrentWork(directory)
    work.receive('描述单对象月度指标，说明口径与证据限制。')
    assert current_state(directory)['phase'] == 'awaiting_delivery'
    packets = []
    def send(route, packet, output, *, before_send, **kwargs):
        before_send()
        packets.append(packet)
        messages = packet['messages']
        text = json.dumps(messages, ensure_ascii=False)
        artifacts = json.loads(messages[1]['content'])['current_artifacts']
        assert artifacts['execution_results']['values_visible_to_model'] is False
        assert artifacts['execution_results']['location'] == '本地页面的“本地计算结果”表'
        assert '等待批准' not in text
        assert str(source) not in text
        for forbidden in ('0.3723', '1.7527'):
            assert forbidden not in text
        assert '尚未含并列' not in text
        assert '传感器' in text and '样例未含并列' in text
        if len(packets) == 1:
            assert any(m['role'] == 'system' and
                       'execution_completed' in str(m) for m in messages)
            return dict(provider_message={'reasoning_content': 'synthetic reasoning'}, content='', tool_calls=[dict(id='saved-review', type='function',
                function=dict(name='review_execution', arguments='{}'))])
        assert not any('execution_completed' in str(m) for m in messages)
        assert any(m['role'] == 'tool' for m in messages)
        return dict(provider_message={'reasoning_content': 'synthetic reasoning'}, content='固定回件交付，日历仍待核查。', tool_calls=[])
    monkeypatch.setattr(agent.model_channel, 'send_once', send)
    monkeypatch.setattr(agent.model_channel, 'configured_route', lambda **kwargs: {'max_output': 100, 'model': 'deepseek-v4-pro'})
    monkeypatch.setattr(web, 'ROOT', tmp_path)
    client = TestClient(web.app)
    body = dict(plan_id=identity, approved=True, start=True)
    response = client.post('/research/april-copy/execute', json=body)
    assert response.status_code == 200, response.text
    assert len(packets) == 2
    assert current_state(directory)['delivered']
    assert client.post('/research/april-copy/execute', json=body).status_code == 200
    assert len(packets) == 2
    page = client.get('/research/april-copy')
    assert page.status_code == 200 and '固定回件交付' in page.text
    assert '交易日历尚未核对' in page.text
    with web._runs:
        assert client.post('/research/april-copy/execute', json=body).status_code == 409
    assert len(packets) == 2
    assert before == {path.name: path.read_bytes() for path in paths}
