import json

import pytest
from app.domains import configuration  # Establish the shared project import root.


def test_ark_messages_preserves_system_and_conversation(monkeypatch):
    from app.shared.llm.ark_messages import call_ark_messages
    captured = {}

    class Session:
        def __enter__(self): return self
        def __exit__(self, *_): pass
        def post(self, url, **kwargs):
            captured.update(url=url, **kwargs)
            return Reply()

    class Reply:
        status_code = 200
        def raise_for_status(self): pass
        def json(self):
            return {'model': 'deployment', 'stop_reason': 'end_turn',
                    'content': [{'type': 'text', 'text': '{"ok":true}'}],
                    'usage': {'input_tokens': 10, 'output_tokens': 5}}

    monkeypatch.setattr('app.shared.llm.ark_messages.requests.Session', Session)
    config = {'ARK_READING_API_KEY': 'test-key', 'ARK_READING_MODEL': 'deployment',
              'ARK_READING_MESSAGES_URL': 'https://ark.cn-beijing.volces.com/api/compatible/v1/messages'}
    result = call_ark_messages(config, [{'role': 'system', 'content': 'one'},
        {'role': 'system', 'content': 'two'}, {'role': 'user', 'content': 'question'}],
        max_tokens=32768, response_format={'type': 'json_object'}, temperature=0.3)
    body = json.loads(captured['data'])
    assert body['system'] == 'one\n\ntwo'
    assert body['messages'] == [{'role': 'user', 'content': 'question'}]
    assert body['output_format'] == {'type': 'json_object'}
    assert body['max_tokens'] == 32768
    assert captured['allow_redirects'] is False
    assert result['model'] == 'deployment' and result['usage']['input_tokens'] == 10


def test_ark_missing_configuration_never_sends(monkeypatch):
    from app.shared.llm.ark_messages import call_ark_messages
    monkeypatch.setattr('app.shared.llm.ark_messages.requests.Session', lambda: pytest.fail('must not send'))
    with pytest.raises(ValueError, match='configuration_required'):
        call_ark_messages({}, [], max_tokens=100)


@pytest.mark.parametrize(('reason', 'expected'), [('max_tokens', 'max_tokens'),
    ('tool_use', 'tool_use'), ('untrusted arbitrary content', 'unknown')])
def test_ark_incomplete_response_reports_safe_end_reason(monkeypatch, reason, expected):
    from app.shared.llm.ark_messages import call_ark_messages

    class Reply:
        status_code = 200
        def raise_for_status(self): pass
        def json(self):
            return {'model': 'deployment', 'stop_reason': reason,
                    'content': [{'type': 'text', 'text': 'partial answer must not be consumed'}]}

    class Session:
        def __enter__(self): return self
        def __exit__(self, *_): pass
        def post(self, *args, **kwargs): return Reply()

    monkeypatch.setattr('app.shared.llm.ark_messages.requests.Session', Session)
    config = {'ARK_READING_API_KEY': 'test-key', 'ARK_READING_MODEL': 'deployment',
              'ARK_READING_MESSAGES_URL': 'https://ark.cn-beijing.volces.com/api/compatible/v1/messages'}
    with pytest.raises(ValueError, match='ark_incomplete_response:status=200:stop_reason=' + expected):
        call_ark_messages(config, [{'role': 'user', 'content': 'test'}], max_tokens=100)


def test_domain_route_uses_explicit_ark_slot_not_news_fallback(monkeypatch):
    from app.shared.llm.llm_gateway import LLMGateway
    from app.shared.llm.key_pool import KeyPool
    from app.db.connection import get_project_root
    monkeypatch.setenv('ARK_READING_API_KEY', 'test-key')
    gateway = LLMGateway(str(get_project_root() / 'config/llm_routing.yaml'))
    slots = KeyPool(gateway=gateway, config_path=str(gateway.config_path)).eligible_slots(
        'L0a_domain_wizard', '__system__', gateway.get_task_chain('L0a_domain_wizard'))
    assert slots[0].slot_id == 'ark_domain'
    assert 'ark-deepseek' not in gateway.get_task_chain('L0b_preview_chat')


@pytest.mark.parametrize('task', ['object_identity_resolve_v1', 'object_profile_extract_v1', 'object_relation_proposal_v1'])
def test_creation_tasks_share_explicit_ark_route(monkeypatch, task):
    from app.shared.llm.llm_gateway import LLMGateway
    from app.shared.llm.key_pool import KeyPool
    from app.db.connection import get_project_root
    monkeypatch.setenv('ARK_READING_API_KEY', 'test-key')
    gateway = LLMGateway(str(get_project_root() / 'config/llm_routing.yaml'))
    assert gateway.get_task_chain(task) == ['ark-deepseek']
    slots = KeyPool(gateway=gateway, config_path=str(gateway.config_path)).eligible_slots(
        task, '__system__', gateway.get_task_chain(task))
    assert [slot.slot_id for slot in slots] == ['ark_domain']


def test_gateway_ark_uses_existing_credentials_and_bounded_json_request(monkeypatch):
    from app.shared.llm.llm_gateway import LLMGateway
    from app.db.connection import get_project_root
    gateway = LLMGateway(str(get_project_root() / 'config/llm_routing.yaml'))
    calls = []
    monkeypatch.setattr(gateway, '_resolve_api_key', lambda _: 'test-key')
    monkeypatch.setattr(gateway, '_env_value', lambda key: 'test-config')

    def reply(config, messages, **kwargs):
        calls.append(kwargs)
        return {'raw': '{"ok":true}', 'model': 'deployment',
                'usage': {'input_tokens': 10, 'output_tokens': 5}}

    monkeypatch.setattr('app.shared.llm.ark_messages.call_ark_messages', reply)
    assert gateway._call_model('ark-deepseek', [{'role': 'user', 'content': 'test'}],
        0.3, max_tokens=40000, response_format={'type': 'json_object'}) == '{"ok":true}'
    assert calls == [{'max_tokens': 32768, 'response_format': {'type': 'json_object'}, 'temperature': 0.3}]


def test_relation_proposals_use_full_existing_ark_output_budget():
    from app.llm.prompts import get_prompt_contract
    assert get_prompt_contract('object_relation_proposal_v1').model['max_tokens'] == 32768
