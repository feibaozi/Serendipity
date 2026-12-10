from importlib import import_module
from concurrent.futures import ThreadPoolExecutor
import json
import threading
from types import SimpleNamespace

import pytest
import requests


def module():
    return import_module('app.news_policy.model_transport')


@pytest.fixture(autouse=True)
def independent_test_pools():
    module()._POOLS.clear()
    yield
    module()._POOLS.clear()


def test_validation_feedback_is_separate_from_frozen_business_messages():
    task = {'prompt': 'Frozen rules', 'packet': {'news': 'Original source'},
            'validation_feedback': {'error': 'Extra inputs are not permitted'}}
    messages = module()._messages(task)
    assert messages[:2] == [{'role': 'system', 'content': 'Frozen rules'},
                           {'role': 'user', 'content': json.dumps(task['packet'], ensure_ascii=False)}]
    assert len(messages) == 3 and 'Extra inputs' in messages[2]['content']


def response(status=200, body=None):
    result = requests.Response()
    result.status_code = status
    result._content = json.dumps(body or {}).encode()
    result.url = 'https://api.typesafe.ai/v1/systemone'
    return result


def test_permanent_ark_failure_is_quarantined_for_queued_tasks(monkeypatch):
    m = module()
    monkeypatch.setattr(m, 'ARK_SLOTS', threading.BoundedSemaphore(1))
    calls = []
    def primary(_):
        raise requests.HTTPError(response=response(402))
    def ark(_):
        calls.append('ark')
        raise requests.HTTPError(response=response(403))
    transport = m.GenerativeTransport(primary=primary, ark=ark, primary_unavailable=lambda:True)
    def execute(_):
        with pytest.raises(m.ModelTransportError):
            transport({})
    with ThreadPoolExecutor(max_workers=6) as pool:
        list(pool.map(execute,range(6)))
    assert calls == ['ark']
    assert transport.unavailable


def test_ark_rate_limit_does_not_permanently_disable_later_tasks():
    m = module()
    calls = []
    def primary(_):
        raise requests.HTTPError(response=response(402))
    def ark(_):
        calls.append('ark')
        raise requests.HTTPError(response=response(429))
    transport = m.GenerativeTransport(primary=primary, ark=ark, primary_unavailable=lambda:True)
    for _ in range(2):
        with pytest.raises(m.ModelTransportError):
            transport({})
    assert len(calls)==2
    assert not transport.unavailable


def test_disabled_ark_does_not_disable_a_healthy_primary():
    m = module()
    primary_calls = []
    def primary(_):
        primary_calls.append(True)
        if len(primary_calls)==1:
            raise requests.HTTPError(response=response(429))
        return {'raw':'{}','model':'test'}
    def ark(_):
        raise requests.HTTPError(response=response(403))
    transport = m.GenerativeTransport(primary=primary, ark=ark, primary_unavailable=lambda:False)
    with pytest.raises(m.ModelTransportError):
        transport({})
    assert not transport.unavailable
    assert transport({})['raw']=='{}'


class Session:
    def __init__(self, responses):
        self.responses = iter(responses)
        self.calls = []
        self.closed = False

    def post(self, url, **kwargs):
        self.calls.append((url, kwargs))
        value = next(self.responses)
        if isinstance(value, Exception): raise value
        return value

    def close(self):
        self.closed = True


def test_jev_rotates_only_explicitly_exhausted_key_and_keeps_next_slot():
    session = Session([response(402, {'error':{'code':'insufficient_quota'}}),
                       response(body={'model':'jev', 'answers':{}}),
                       response(body={'model':'jev', 'answers':{}})])
    with module().JevClient(['first-secret','second-secret'], session_factory=lambda:session,
                           before_attempt=lambda _:None) as client:
        first = client.post({'state':'fixture'})
        client.post({'state':'fixture'})
    assert [call[1]['headers']['Authorization'] for call in session.calls] == [
        'Bearer first-secret','Bearer second-secret','Bearer second-secret']
    assert len(first['execution']['attempts']) == 2
    assert 'secret' not in json.dumps(first)
    assert session.closed


@pytest.mark.parametrize('status,code', [(429,'rate_limit_exceeded'),(401,'invalid_api_key'),(403,'authentication_error')])
def test_jev_authentication_and_rate_limit_are_not_credit_rotation(status, code):
    session = Session([response(status, {'error':{'code':code}})])
    with module().JevClient(['one','two'], session_factory=lambda:session,
                           before_attempt=lambda _:None) as client:
        with pytest.raises(module().ModelTransportError): client.post({'state':'fixture'})
    assert len(session.calls) == 1


def test_jev_network_failure_is_not_automatically_retried():
    session = Session([requests.Timeout('provider private detail')])
    with module().JevClient(['one','two'], session_factory=lambda:session,
                           before_attempt=lambda _:None) as client:
        with pytest.raises(module().ModelTransportError) as error: client.post({'state':'fixture'})
    assert len(session.calls) == 1
    assert 'private' not in str(error.value)


def test_numbered_keys_are_ordered_and_deduplicated():
    assert module().jev_keys({'TYPESAFE_API_KEY_10':'ten','TYPESAFE_API_KEY_2':'two',
        'TYPESAFE_API_KEY':'one','TYPESAFE_API_KEY_3':'two','JEV_API_KEY':'relay'}) == ['one','two','ten']


def test_jev_load_balances_accounts_and_shares_limits_between_clients():
    session = Session([response(), response(), response()])
    with module().JevClient(['load-one', 'load-two'], session_factory=lambda:session) as first, \
         module().JevClient(['load-one', 'load-two'], session_factory=lambda:session) as second:
        assert first.pool is second.pool
        for client in (first, second, first):
            client.post({'state': 'fixture'})
    assert [c[1]['headers']['Authorization'] for c in session.calls] == [
        'Bearer load-one', 'Bearer load-two', 'Bearer load-one']


def test_configured_deepseek_two_accounts_allow_32_not_16_total(monkeypatch):
    import openai
    m = module()
    monkeypatch.setattr(m, 'settings', lambda: {'DS_KEY':'account-one', 'DS_KEY_2':'account-two'})
    monkeypatch.setattr(m.yaml, 'safe_load', lambda _: {'available_models': {'deepseek-flash': {
        'active': True, 'api_endpoint': 'https://api.deepseek.com/v1',
        'api_key_env': 'DS_KEY', 'max_output': 16384}}})
    barrier = threading.Barrier(32)
    calls, lock = [], threading.Lock()
    class OpenAI:
        def __init__(self, **kw):
            self.key = kw['api_key']
            assert kw['max_retries'] == 0
            self.chat = SimpleNamespace(completions=self)
        def __enter__(self): return self
        def __exit__(self, *_): pass
        def create(self, **kw):
            with lock: calls.append(self.key)
            barrier.wait(timeout=10)
            return SimpleNamespace(choices=[SimpleNamespace(finish_reason='stop',
                message=SimpleNamespace(content='{}'))], model='fixture', usage=None)
    monkeypatch.setattr(openai, 'OpenAI', OpenAI)
    transports = [m.GenerativeTransport.configured(), m.GenerativeTransport.configured()]
    with ThreadPoolExecutor(max_workers=32) as pool:
        futures = [pool.submit(transports[i % 2], {'prompt':'test', 'packet':{}}) for i in range(32)]
        replies = [future.result(timeout=15) for future in futures]
    assert calls.count('account-one') == calls.count('account-two') == 16
    assert {r['execution']['attempts'][0]['account_id'] for r in replies} == {'0', '1'}
    assert 'account-one' not in json.dumps(replies)


def test_source_low_is_task_local_and_preserves_generation_defaults(monkeypatch):
    import openai
    m = module()
    monkeypatch.setattr(m, 'settings', lambda: {'DS_KEY': 'fixture'})
    config = {'active': True, 'api_endpoint': 'https://api.deepseek.com/v1',
              'api_key_env': 'DS_KEY', 'max_output': 16384,
              'extra_params': {'thinking': {'type': 'enabled'}}}
    monkeypatch.setattr(m.yaml, 'safe_load', lambda _: {'available_models': {'deepseek-flash': config}})
    calls = []
    class SDK:
        def __init__(self, **kw): self.chat = SimpleNamespace(completions=self)
        def __enter__(self): return self
        def __exit__(self, *_): pass
        def create(self, **kw):
            calls.append(kw)
            return SimpleNamespace(choices=[SimpleNamespace(finish_reason='stop',
                message=SimpleNamespace(content='{}'))], model='fixture', usage=None)
    monkeypatch.setattr(openai, 'OpenAI', SDK)
    transport = m.GenerativeTransport.configured()
    source_reply = transport({'prompt': 'source', 'packet': {}, 'execution_mode': 'source_low'})
    navigation_reply = transport({'prompt': 'navigation', 'packet': {}})
    assert source_reply['execution']['applied_mode'] == 'source_low'
    assert navigation_reply['execution']['applied_mode'] == 'configured'
    assert calls[0]['extra_body'] == {'thinking': {'type': 'enabled'}, 'reasoning_effort': 'low'}
    assert calls[1]['extra_body'] == {'thinking': {'type': 'enabled'}}
    assert calls[0]['max_tokens'] == calls[1]['max_tokens'] == 16384
    assert config['extra_params'] == {'thinking': {'type': 'enabled'}}


def test_four_jev_accounts_have_independent_request_windows():
    barrier = threading.Barrier(16)
    calls, lock = [], threading.Lock()
    class ConcurrentSession:
        def post(self, url, **kw):
            with lock:
                calls.append(kw['headers']['Authorization'])
            barrier.wait(timeout=10)
            return response()
        def close(self): pass
    with module().JevClient(['j1','j2','j3','j4'], session_factory=ConcurrentSession) as client:
        with ThreadPoolExecutor(max_workers=16) as workers:
            replies = list(workers.map(lambda _: client.post({'state':'small'}), range(16)))
    assert all(calls.count('Bearer j'+str(i)) == 4 for i in range(1,5))
    assert len(replies)==16


def test_invalid_jev_key_is_quarantined_without_retrying_current_task():
    session = Session([response(401), response()])
    with module().JevClient(['bad','good'], session_factory=lambda:session) as client:
        with pytest.raises(module().ModelTransportError):
            client.post({'state':'first'})
        assert len(session.calls)==1
        client.post({'state':'next independent task'})
    assert [c[1]['headers']['Authorization'] for c in session.calls] == ['Bearer bad','Bearer good']


def test_deepseek_exhausted_account_is_not_recalled_by_later_tasks(monkeypatch):
    import openai
    m = module()
    monkeypatch.setattr(m, 'settings', lambda: {'DS_KEY':'empty', 'DS_KEY_2':'healthy'})
    monkeypatch.setattr(m.yaml, 'safe_load', lambda _: {'available_models': {'deepseek-flash': {
        'active': True, 'api_endpoint': 'https://api.deepseek.com/v1',
        'api_key_env': 'DS_KEY', 'max_output': 16384}}})
    calls = []
    class Exhausted(Exception): status_code = 402
    class OpenAI:
        def __init__(self, **kw):
            self.key = kw['api_key']
            self.chat = SimpleNamespace(completions=self)
        def __enter__(self): return self
        def __exit__(self, *_): pass
        def create(self, **kw):
            calls.append(self.key)
            if self.key == 'empty': raise Exhausted()
            return SimpleNamespace(choices=[SimpleNamespace(finish_reason='stop',
                message=SimpleNamespace(content='{}'))], model='fixture', usage=None)
    monkeypatch.setattr(openai, 'OpenAI', OpenAI)
    transport = m.GenerativeTransport.configured()
    transport.ark = lambda _: {'raw':'{}', 'model':'fixture'}
    replies = [transport({'prompt':'rules', 'packet':{}}) for _ in range(3)]
    assert calls == ['empty','healthy','healthy']
    assert [r['execution']['provider'] for r in replies] == [
        'volcengine_ark','deepseek_official','deepseek_official']


def test_deepseek_transport_failure_uses_ark_once_without_leaking_secret():
    class Failed(Exception): status_code = 402
    calls = []
    def primary(task):
        calls.append('deepseek')
        raise Failed('secret provider error')
    def ark(task):
        calls.append('ark')
        return {'raw':'{}','model':'ark-model','usage':{'input_tokens':10}}
    transport = module().GenerativeTransport(primary=primary, ark=ark)
    reply = transport({'prompt':'rules', 'packet':{'fixture':True}})
    assert calls == ['deepseek','ark']
    assert reply['model'] == 'ark-model'
    assert reply['execution']['provider'] == 'volcengine_ark'
    assert reply['execution']['attempts'][0]['http_status'] == 402
    assert 'secret' not in json.dumps(reply)


def test_bad_request_or_invalid_model_output_does_not_trigger_provider_fallback():
    class BadRequest(Exception): status_code = 400
    for failure in (BadRequest(), ValueError('incomplete_response')):
        def primary(task): raise failure
        transport = module().GenerativeTransport(primary=primary, ark=lambda _:pytest.fail('Unexpected fallback'))
        with pytest.raises(module().ModelTransportError): transport({'prompt':'rules','packet':{}})


def test_rate_gate_rejects_oversized_single_request_instead_of_waiting_or_truncating():
    with module().JevClient(['oversized'], session_factory=lambda:Session([])) as client:
        with pytest.raises(ValueError, match='budgets'):
            client.post({'state':'x'*200000})


def test_jev_context_error_keeps_safe_provider_code_without_response_content():
    session = Session([response(400, {'detail':{'error_type':'max_tokens_exceeded',
                                              'message':'private input one-secret'}})])
    with module().JevClient(['one-secret'], session_factory=lambda:session,
                           before_attempt=lambda _:None) as client:
        with pytest.raises(module().ModelTransportError) as error:
            client.post({'state':'fixture'})
    assert error.value.execution['attempts'][0]['error_type'] == 'max_tokens_exceeded'
    assert len(session.calls) == 1
    assert 'private' not in str(error.value) and 'one-secret' not in str(error.value)


def test_requests_http_error_status_is_recognized_without_echoing_body():
    error=requests.HTTPError('private provider details',response=response(503))
    assert module().should_fallback(error)


def test_ark_http_error_keeps_response_status_in_execution_audit():
    class PrimaryFailed(Exception): status_code=402
    def primary(_): raise PrimaryFailed()
    def ark(_): raise requests.HTTPError('private provider details',response=response(429))
    with pytest.raises(module().ModelTransportError) as failure:
        module().GenerativeTransport(primary=primary,ark=ark)({'prompt':'rules','packet':{}})
    assert failure.value.execution['attempts'][-1]['http_status']==429
    assert 'private' not in str(failure.value)


def test_ark_allows_eight_requests_but_keeps_a_shared_bound_across_transports():
    class PrimaryFailed(Exception):
        status_code = 402

    lock = threading.Lock()
    saturated, release = threading.Event(), threading.Event()
    active = maximum = 0

    def primary(_):
        raise PrimaryFailed()

    def ark(_):
        nonlocal active, maximum
        with lock:
            active += 1
            maximum = max(maximum, active)
            if active == 8:
                saturated.set()
        try:
            if not release.wait(10):
                raise TimeoutError('test release was not signalled')
            return {'raw': '{}', 'model': 'fixture'}
        finally:
            with lock:
                active -= 1

    transports = [module().GenerativeTransport(primary=primary, ark=ark) for _ in range(2)]
    with ThreadPoolExecutor(max_workers=16) as pool:
        futures = [pool.submit(transports[i % 2], {'prompt': 'fixture', 'packet': {}})
                   for i in range(16)]
        try:
            reached_eight = saturated.wait(3)
        finally:
            release.set()
        replies = [future.result(timeout=10) for future in futures]
    assert reached_eight
    assert maximum == 8
    assert active == 0 and len(replies) == 16
