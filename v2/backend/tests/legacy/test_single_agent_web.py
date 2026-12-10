import json
from fastapi.testclient import TestClient
from app.research_lab import single_agent_web as web


def test_followup_uses_same_session_and_escapes_rendered_content(tmp_path, monkeypatch):
    directory = tmp_path / 'conversation'
    directory.mkdir()
    (directory / 'checkpoint.sqlite').touch()
    (directory / 'current.json').write_text(json.dumps({'answer': '<script>bad</script>'}))
    (directory / 'plan.json').write_text(json.dumps(dict(plan_id='a' * 64,
        source_metadata=dict(table_label='Test plan'), unit='%', zero_is_valid=True,
        selection=dict(symbols=['X'], fields=['value'], start='2026-01-01', end='2026-01-31'))))
    monkeypatch.setattr(web, 'ROOT', tmp_path)
    calls = []
    monkeypatch.setattr(web, 'run', lambda path, text: calls.append((path, text)) or 'Continued')
    client = TestClient(web.app)
    page = client.get('/research/conversation')
    assert '&lt;script&gt;bad&lt;/script&gt;' in page.text
    assert 'Test plan' in page.text and '<textarea' in page.text
    assert client.post('/research/conversation/messages', json={'text': 'Continue'}).json() == {'answer': 'Continued'}
    assert calls == [(directory, 'Continue')]
    with web._runs:
        assert client.post('/research/conversation/messages', json={'text': 'Again'}).status_code == 409
    assert len(calls) == 1
    assert client.post('/research/missing/messages', json={'text': 'Go'}).status_code == 404


def test_plan_submission_requires_trial_and_grants_no_authority(tmp_path):
    from app.research_lab.single_agent import research_tools
    submit = next(t for t in research_tools(tmp_path) if t.name == 'submit_plan')
    selection = dict(op='library_qualify', candidate_id='library_'+'a'*64,
        symbol_field='symbol', date_field='date', symbols=['X'], fields=['value'],
        start='2025-01-01', end='2025-01-31')
    assert submit.invoke({'rationale': 'Plan', 'selection': selection})['status'] == 'not_ready'
