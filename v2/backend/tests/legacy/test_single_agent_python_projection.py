"""Only current file indexes enter context; source is available via native tools."""
import base64
import json
from types import SimpleNamespace

from app.research_lab.execution import write_json
from app.research_lab.single_agent_context import CurrentWork
from app.research_lab.planning import seal
from app.research_lab import single_agent as agent


def test_current_code_is_not_repeated_in_plan_or_current_context(tmp_path):
    method = dict(version='v1', files={'method.py': dict(data=base64.b64encode(b'distinct source text').decode(), mode=384)})
    write_json(tmp_path / 'method.json', method)
    plan = dict(method=method, dataset={'inputs': {}}, resource_budgets={}, outputs=[],
                research_purpose='fixture', limitations=[], synthetic_trial={}, source_version='fixture')
    plan['plan_id'] = seal(plan)
    write_json(tmp_path / 'plan.json', plan)
    result = CurrentWork(tmp_path).results()
    assert result['current_method']['files'] == ['method.py']
    assert 'distinct source text' not in json.dumps(result)
    assert method['files']['method.py']['data'] not in json.dumps(result)
    write_json(tmp_path / 'method.json', dict(method, version='v2'))
    result = CurrentWork(tmp_path).results()
    assert result['state']['phase'] == 'plan_outdated'
    assert result['plan'] == {'status': 'outdated'} and 'trial' not in result


def test_unknown_model_request_stops_before_container_or_send(tmp_path, monkeypatch):
    monkeypatch.setattr(agent, 'require_runtime', lambda: None)
    monkeypatch.setattr(agent.model_channel, 'configured_route', lambda **kw: {'model': 'deepseek-flash'})
    monkeypatch.setattr(agent, 'connect_local_engine', lambda: (_ for _ in ()).throw(AssertionError('no new execution')))
    write_json(tmp_path / 'pending-request.json', {'request': 'original'})
    (tmp_path / 'requests').mkdir()
    write_json(tmp_path / 'requests/original.json', {'state': 'unknown'})
    import pytest
    with pytest.raises(RuntimeError, match='outcome unknown'):
        agent.run(tmp_path, 'Continue original work')


def test_cli_prints_completed_unicode_answer_without_repeating_research(tmp_path, monkeypatch):
    import io
    import sys
    from contextlib import redirect_stdout
    question = tmp_path / 'question.txt'
    question.write_text('Synthetic question', encoding='utf-8')
    monkeypatch.setattr(agent, 'ROOT', tmp_path)
    monkeypatch.setattr(sys, 'argv', ['research', '--session', 'fixture', '--question-file', str(question)])
    calls = []
    monkeypatch.setattr(agent, 'run', lambda *a, **kw: calls.append('one run') or 'Result: − 研究')
    output = io.BytesIO()
    stream = io.TextIOWrapper(output, encoding='gbk')
    with redirect_stdout(stream): agent.main()
    stream.flush()
    assert output.getvalue().decode('utf-8').splitlines() == ['Result: − 研究']
    assert calls == ['one run']
