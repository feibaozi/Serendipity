from copy import deepcopy
import json
from types import SimpleNamespace

import pytest

from app.news_policy.deepseek_screening import DeepSeekScreening, DeepSeekScreeningClient, validate_response
from app.news_policy.screening_store import ScreeningStore, run_screening
from app.news_policy.traversal import Network, DEEPSEEK_CONTRACT
from app.news_policy.traversal import digest
from app.db import connection
from test_screening_store import world, recall
from test_news_screening_executor import Index


class Client:
    def __init__(self): self.calls = []
    def post(self, body):
        self.calls.append(deepcopy(body))
        return {'body': {'model': 'deepseek-flash', 'finish_reason': 'stop',
                         'raw': json.dumps({q: 'include' for q in body['questions']})}}


def test_routes_have_separate_run_task_identity_and_frozen_success(world):
    conn = connection.get_conn()
    try:
        old = run_screening(conn, network=world, recall=recall(world), executor=lambda _: {'decision': 'exclude'})
        net = Network(world.graph, world.profiles, world.source, world.events, contract=DEEPSEEK_CONTRACT)
        client = Client()
        engine = DeepSeekScreening(Index(), client=client)
        new = run_screening(conn, network=net, recall=recall(net), batch_executor=engine)
        assert new['status'] == 'complete' and new['candidates'] == ['a', 'b']
        assert old['check_coverage']['run_key'] != new['check_coverage']['run_key']
        assert not set(old['task_keys']) & set(new['task_keys'])
        assert client.calls
        before = len(client.calls)
        assert run_screening(conn, network=net, recall=recall(net), batch_executor=engine) == new
        assert len(client.calls) == before
        for body in client.calls:
            state = json.loads(body['state'])
            assert state['contract'] == DEEPSEEK_CONTRACT and state['local_views']
            assert body['model'] == 'deepseek-flash'
    finally: conn.close()


@pytest.mark.parametrize('raw', ['{"q0":"include","q0":"exclude"}', '{"q0":"unknown"}',
                                 '{"q1":"include"}', '{"q0":"include","extra":1}'])
def test_invalid_binary_does_not_admit(raw):
    with pytest.raises(ValueError):
        validate_response({'raw': raw, 'model': 'test', 'finish_reason': 'stop'}, {'q0': None})


def test_official_screening_explicitly_disables_thinking(monkeypatch):
    import openai
    import app.news_policy.model_transport as transport
    transport._POOLS.clear()
    seen = []
    class SDK:
        def __init__(self, **kwargs):
            assert kwargs['base_url'] == 'https://api.deepseek.com/v1'
            assert kwargs['max_retries'] == 0
            self.chat = SimpleNamespace(completions=self)
        def __enter__(self): return self
        def __exit__(self, *_): pass
        def create(self, **kwargs):
            seen.append(kwargs)
            return SimpleNamespace(model='deepseek-flash', usage=None, choices=[SimpleNamespace(
                finish_reason='stop', message=SimpleNamespace(content='{"q0":"include"}'))])
    monkeypatch.setattr(openai, 'OpenAI', SDK)
    client = DeepSeekScreeningClient(keys=['fixture'])
    result = client.post({'questions': {'q0': None}, 'state': '{}', 'prompt': 'rules'})
    assert seen[0]['extra_body'] == {'thinking': {'type': 'disabled'}}
    assert seen[0]['max_tokens'] == 256
    assert validate_response(result['body'], {'q0': None}) == {'q0': {'decision': 'include'}}


def test_wrong_route_rejected_before_call(world):
    conn = connection.get_conn()
    try:
        store = ScreeningStore(conn)
        key = store.declare(world.packet(world.events[0], 'entry', 'a'))
        client = Client()
        with pytest.raises(ValueError, match='contract_mismatch'):
            DeepSeekScreening(Index(), client=client).execute(store, [key])
        assert not client.calls
    finally: conn.close()


def test_deepseek_groups_ready_tasks_by_object_without_changing_payload(world):
    event2 = deepcopy(world.events[0])
    event2['event_id'] = 'e1'
    net = Network(world.graph, world.profiles, world.source, world.events + [event2],
                  contract=DEEPSEEK_CONTRACT)
    engine = DeepSeekScreening(Index(), client=Client())
    for event in net.events:
        engine.channels.events[event['event_id']] = {'candidates': {}}
    items = []
    for event, oid in [(net.events[0], 'b'), (net.events[1], 'a'),
                       (net.events[0], 'a'), (net.events[1], 'b')]:
        packet = net.packet(event, 'entry', oid)
        items.append((digest(packet), packet, engine.channels.evidence(packet)))
    groups = list(engine._groups(items))
    flattened = [item for group in groups for item in group]
    assert [item[1]['target_id'] for item in flattened] == ['a', 'a', 'b', 'b']
    assert {key: (p, e) for key, p, e in flattened} == {key: (p, e) for key, p, e in items}
    from app.news_policy.screening_wire import unpack, local_input
    for group in groups:
        state = json.loads(engine._body(group)['state'])
        packets = unpack(state)
        for i, (_, packet, evidence) in enumerate(group):
            assert packets[f'q{i}'] == packet
            assert local_input(state, f'q{i}') == evidence


def test_deepseek_keeps_first_reference_for_identical_views(world):
    from app.news_policy.screening_wire import make_body, local_input, unpack

    event1 = world.events[0]
    event2 = {**event1, 'event_id': 'second'}
    net = Network(world.graph, world.profiles, world.source, [event1, event2],
                  contract=DEEPSEEK_CONTRACT)
    packets = {f'q{i}': net.packet(event, 'entry', 'a') for i, event in enumerate(net.events)}
    evidence = {key: {'target': {'object_id': 'a', 'channels': []}} for key in packets}
    items = [(key, packet, evidence[key]) for key, packet in packets.items()]
    original = json.loads(make_body(packets, evidence)['state'])
    state = json.loads(DeepSeekScreening._body(items)['state'])
    first = original['local_evidence']['q0']['target_view_ref']
    assert len(original['local_views']) == 2
    assert list(state['local_views']) == [first]
    assert state['local_evidence']['q1']['target_view_ref'] == first
    assert list(state['tasks']) == list(original['tasks'])
    assert unpack(state) == packets
    assert all(local_input(state, key) == evidence[key] for key in packets)
    single = {'q0': packets['q0']}
    assert DeepSeekScreening._body(items[:1])['state'] == make_body(single, {'q0': evidence['q0']})['state']


def test_deepseek_screening_client_rotates_on_402_and_skips_disabled_slot(monkeypatch):
    import openai
    import app.news_policy.model_transport as transport

    transport._POOLS.clear()
    calls = []

    class InsufficientBalance(Exception):
        status_code = 402

    class SDK:
        def __init__(self, **kwargs):
            self.key = kwargs['api_key']
            self.chat = SimpleNamespace(completions=self)

        def __enter__(self):
            return self

        def __exit__(self, *_):
            pass

        def create(self, **kwargs):
            calls.append(self.key)
            if self.key == 'slot-exhausted':
                raise InsufficientBalance('balance depleted')
            return SimpleNamespace(
                model='deepseek-flash',
                usage=None,
                choices=[SimpleNamespace(finish_reason='stop', message=SimpleNamespace(content='{"q0":"include"}'))],
            )

    monkeypatch.setattr(openai, 'OpenAI', SDK)
    client = DeepSeekScreeningClient(keys=['slot-exhausted', 'slot-healthy'])
    body = {'questions': {'q0': None}, 'state': '{}', 'prompt': 'rules'}

    first = client.post(body)
    assert validate_response(first['body'], {'q0': None}) == {'q0': {'decision': 'include'}}
    assert first['execution']['account_id'] == '1'
    assert first['execution']['attempts'][0]['http_status'] == 402
    assert '0' in client.disabled
    assert not client.unavailable

    second = client.post(body)
    assert second['execution']['account_id'] == '1'
    assert calls == ['slot-exhausted', 'slot-healthy', 'slot-healthy']


def test_deepseek_screening_client_raises_when_all_slots_402_and_does_not_retry_500(monkeypatch):
    import openai
    import app.news_policy.model_transport as transport

    transport._POOLS.clear()

    class HttpErr(Exception):
        def __init__(self, code):
            self.status_code = code

    calls = []

    class All402SDK:
        def __init__(self, **kwargs):
            self.key = kwargs['api_key']
            self.chat = SimpleNamespace(completions=self)

        def __enter__(self):
            return self

        def __exit__(self, *_):
            pass

        def create(self, **kwargs):
            calls.append(self.key)
            raise HttpErr(402)

    monkeypatch.setattr(openai, 'OpenAI', All402SDK)
    client = DeepSeekScreeningClient(keys=['k1', 'k2'])
    body = {'questions': {'q0': None}, 'state': '{}', 'prompt': 'rules'}
    with pytest.raises(transport.ModelTransportError) as err:
        client.post(body)
    assert calls == ['k1', 'k2']
    assert client.unavailable
    assert len(err.value.execution['attempts']) == 2

    transport._POOLS.clear()
    calls_500 = []

    class Server500SDK:
        def __init__(self, **kwargs):
            self.key = kwargs['api_key']
            self.chat = SimpleNamespace(completions=self)

        def __enter__(self):
            return self

        def __exit__(self, *_):
            pass

        def create(self, **kwargs):
            calls_500.append(self.key)
            raise HttpErr(500)

    monkeypatch.setattr(openai, 'OpenAI', Server500SDK)
    client2 = DeepSeekScreeningClient(keys=['k1', 'k2'])
    with pytest.raises(transport.ModelTransportError):
        client2.post(body)
    assert calls_500 == ['k1']
    assert not client2.disabled
