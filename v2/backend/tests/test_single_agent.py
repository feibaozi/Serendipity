from app.research_lab import single_agent as agent


def test_sdk_roundtrip_uses_tool_result(tmp_path, monkeypatch):
    monkeypatch.setattr(agent, 'require_runtime', lambda: None)
    monkeypatch.setattr(agent.model_channel, 'configured_route', lambda **kwargs: {'max_output': 100, 'model': 'deepseek-v4-pro'})
    monkeypatch.setattr(agent.library_metadata, 'discover', lambda *a, **kw:
        dict(items=[dict(candidate_id='synthetic')], page={}, facets={}, catalogue_version='v'))
    source = tmp_path / 'metadata'
    (source / '.qdc').mkdir(parents=True)
    (source / '.qdc/marker.json').write_text('{}')
    (source / '数据字典.json').write_text('{}')
    monkeypatch.setattr(agent.library_metadata, '_source_root', lambda: source)
    calls = []
    def send(route, packet, output, *, before_send, **kwargs):
        before_send()
        calls.append(packet)
        if len(calls) == 1:
            return dict(provider_message={'reasoning_content': 'synthetic reasoning'}, content='', tool_calls=[dict(id='one', type='function',
                function=dict(name='catalogue', arguments='{}'))])
        assert any(m.get('role') == 'tool' and m.get('tool_call_id') == 'one'
                   and 'synthetic' in m['content'] for m in packet['messages'])
        return dict(provider_message={'reasoning_content': 'synthetic reasoning'}, content='Metadata located, actual coverage remains unverified.', tool_calls=[])
    monkeypatch.setattr(agent.model_channel, 'send_once', send)
    assert 'unverified' in agent.run(tmp_path / 'session', 'Locate metadata')
    assert len(calls) == 2
    assert len(list((tmp_path / 'session/tools').glob('*.json'))) == 1
