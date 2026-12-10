"""Catalog semantics only: isolated defaults, no model execution or real settings."""
import json
import sqlite3

import pytest
import yaml
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.api import text_research
from app.llm import workflow_routes as catalog
from app.news_policy import model_transport, research_routes, screening_route


@pytest.fixture
def routes(tmp_path, monkeypatch):
    config = {'DEEPSEEK_API_KEY':'fixture-deepseek', 'DASHSCOPE_API_KEY':'fixture-qwen',
              'TYPESAFE_API_KEY':'fixture-jev', 'NEWS_SCREENING_PROVIDER':'deepseek'}
    for module in (catalog, research_routes, screening_route):
        monkeypatch.setattr(module, 'settings', lambda: config)
    def no_model(*args, **kwargs):
        pytest.fail('catalog access must not execute a model or health probe')
    monkeypatch.setattr(model_transport.GenerativeTransport, 'configured', no_model)
    monkeypatch.setattr(model_transport.requests.sessions.Session, 'request', no_model)
    root = tmp_path / 'project'
    (root / 'config').mkdir(parents=True)
    routing = {'available_models': {
        'deepseek-flash':{'active':True,'api_key_env':'DEEPSEEK_API_KEY'},
        'ark-deepseek':{'active':True,'api_key_env':'ARK_READING_API_KEY'}},
        'llm_runtime':{'key_slots':[
            {'slot_id':'primary','model':'ark-deepseek','task_types':list(catalog.ROUTED_TASKS)},
            {'slot_id':'secondary','model':'deepseek-flash','task_types':list(catalog.ROUTED_TASKS)}],
            'task_preferences':{}}}
    (root / 'config/llm_routing.yaml').write_text(yaml.safe_dump(routing), encoding='utf-8')
    monkeypatch.setattr(catalog, 'get_project_root', lambda: root)
    database = tmp_path / 'routes.db'
    monkeypatch.setattr(text_research, 'get_conn', lambda: sqlite3.connect(database))
    app = FastAPI()
    app.include_router(text_research.router)
    async def local_app(scope, receive, send):
        await app({**scope,'client':('127.0.0.1',5000)}, receive, send)
    return TestClient(local_app, base_url='http://127.0.0.1:8703'), database, config


URL = '/text-research/workflow-routes'


def test_catalog_ownership_contracts_and_read_only_defaults(routes, tmp_path):
    client, database, config = routes
    response = client.get(URL)
    assert response.status_code == 200
    body = response.json()
    tasks = body['tasks']
    assert {key for key, value in tasks.items() if value['editable']} == {'research','screening'}
    assert tasks['research']['current'] == 'qwen'
    assert tasks['screening']['current'] == 'deepseek'
    assert tasks['source']['options'][0]['mode'] == '低推理'
    assert '方舟按部署' in tasks['source']['options'][0]['mode_scope']
    assert tasks['navigation']['options'][0]['mode'] == '按模型配置'
    assert tasks['L0a_domain_wizard']['options'][0]['route_order'] == ['ark-deepseek','deepseek-flash']
    for key, task in tasks.items():
        assert task['config_source'] and task['execution_scope']
        for option in task['options']:
            assert option['contract'] and option['provider_policy'] and option['mode_scope']
            assert option['validation_ref']
            assert option['validation'] == ('configured' if key in catalog.ROUTED_TASKS else 'adopted')
            assert not {'actual_model','actual_provider','healthy'} & option.keys()
    assert [item['id'] for item in tasks['screening']['options']] == ['deepseek','jev']
    assert [item['id'] for item in tasks['research']['options']] == ['qwen','deepseek']
    assert '余额' in body['configured_scope'] and '回执' in body['execution_source']
    assert all(value not in json.dumps(body) for key, value in config.items() if key.endswith('KEY'))
    (tmp_path / 'catalog.json').write_text(json.dumps(body, ensure_ascii=False), encoding='utf-8')
    with sqlite3.connect(database) as conn:
        assert conn.execute("SELECT name FROM sqlite_schema WHERE type='table'").fetchall() == []


@pytest.mark.parametrize('payload', [
    {'source':'qwen'}, {'research':'local'}, {'screening':'qwen'},
    {'research':'qwen','mode':'开启'}, {'navigation':'deepseek'},
])
def test_unapproved_controls_are_rejected(routes, payload):
    client, database, _ = routes
    assert client.put(URL, json=payload).status_code == 422
    with sqlite3.connect(database) as conn:
        assert conn.execute("SELECT name FROM sqlite_schema WHERE type='table'").fetchall() == []


def test_save_only_existing_defaults_without_execution(routes):
    client, database, _ = routes
    before = client.get(URL).json()
    response = client.put(URL, json={'research':'deepseek','screening':'jev'})
    assert response.status_code == 200
    after = response.json()
    assert after['tasks']['research']['current'] == 'deepseek'
    assert after['tasks']['screening']['current'] == 'jev'
    for key in before['tasks']:
        expected = dict(before['tasks'][key])
        if key in {'research','screening'}:
            expected['current'] = after['tasks'][key]['current']
        assert after['tasks'][key] == expected
    with sqlite3.connect(database) as conn:
        assert {row[0] for row in conn.execute("SELECT name FROM sqlite_schema WHERE type='table'")} == {
            'news_research_route_v2','news_screening_route_v2'}


def test_credentials_are_not_health_and_unconfigured_save_is_atomic(routes):
    client, database, config = routes
    del config['TYPESAFE_API_KEY']
    tasks = client.get(URL).json()['tasks']
    assert tasks['screening']['options'][0]['configured']
    assert not tasks['screening']['options'][1]['configured']
    assert client.put(URL, json={'research':'deepseek','screening':'jev'}).status_code == 409
    assert client.get(URL).json()['tasks']['research']['current'] == 'qwen'
    with sqlite3.connect(database) as conn:
        assert conn.execute("SELECT name FROM sqlite_schema WHERE type='table'").fetchall() == []


def test_cross_origin_cannot_save(routes):
    client, _, _ = routes
    assert client.put(URL, json={'research':'deepseek'},
                      headers={'Origin':'https://untrusted.example'}).status_code == 403
