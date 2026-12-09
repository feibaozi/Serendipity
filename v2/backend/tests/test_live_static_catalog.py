import socket
import pytest
from app.news_policy.live_catalog import configured_topology
from app.news_policy import model_transport as transport


@pytest.fixture(autouse=True)
def offline(monkeypatch):
    def deny(*args, **kwargs):
        raise AssertionError('network forbidden')
    monkeypatch.setattr(socket.socket, 'connect', deny)


MODEL = dict(active=True, api_endpoint='https://api.deepseek.com/v1', api_key_env='DEEPSEEK_API_KEY')


def test_idle_config_has_shared_fixed_slots_without_creating_pools():
    before = dict(transport._POOLS)
    config = {'DEEPSEEK_API_KEY': 'test-one', 'DEEPSEEK_API_KEY_2': 'test-two', 'DEEPSEEK_API_KEY_3': 'test-two'}
    t = configured_topology(config, MODEL, 'deepseek', ['source-one'])
    assert t['resources']['deepseek']['capacity'] == 32
    assert len(t['resources']['deepseek']['stages']) == 5
    assert len(t['resources']) == 2
    assert t['resources']['volcengine_ark']['capacity'] is None
    assert transport._POOLS == before
    assert 'test-one' not in str(t) and 'test-two' not in str(t)


def test_selected_jev_and_ark_are_distinct_not_stage_multiplied():
    config = dict(DEEPSEEK_API_KEY='test-d', TYPESAFE_API_KEY='test-j', TYPESAFE_API_KEY_2='test-k',
                  ARK_READING_API_KEY='test-a', ARK_READING_MODEL='test-model',
                  ARK_READING_MESSAGES_URL='https://ark.cn-beijing.volces.com/api/compatible/v1/messages')
    t = configured_topology(config, MODEL, 'jev', [])
    assert t['resources']['typesafe']['capacity'] == 16
    assert t['resources']['typesafe']['stages'] == ['screening']
    assert t['resources']['volcengine_ark']['capacity'] == transport.ARK_CAPACITY
    assert 'screening' not in t['resources']['deepseek']['stages']


def test_only_exact_live_pool_identity_maps(monkeypatch):
    pool = transport.AccountPool(transport.account_limits('deepseek', 1), provider='deepseek')
    monkeypatch.setattr(transport, '_POOLS', {('deepseek', ('test-d',)): pool})
    t = configured_topology({'DEEPSEEK_API_KEY': 'test-d'}, MODEL, 'deepseek', [])
    assert t['runtime_pool_aliases'][pool.observation_id] == 'deepseek'
    t = configured_topology({'DEEPSEEK_API_KEY': 'test-other'}, MODEL, 'deepseek', [])
    assert pool.observation_id not in t['runtime_pool_aliases']


def test_different_generation_and_screening_credentials_do_not_share_pool():
    model = {**MODEL, 'api_key_env': 'ALTERNATIVE_KEY'}
    t = configured_topology({'DEEPSEEK_API_KEY': 'test-d', 'ALTERNATIVE_KEY': 'test-g'}, model, 'deepseek', [])
    assert t['resources']['deepseek_screening']['stages'] == ['screening']
    assert 'screening' not in t['resources']['deepseek']['stages']
