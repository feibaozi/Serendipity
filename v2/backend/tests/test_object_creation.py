import json

import numpy as np
from fastapi import FastAPI
from fastapi.testclient import TestClient
import pytest
import yaml

from app.db import connection
from app.domains import catalog, configuration
from app.object_graph import resolution
from app.object_graph.creation import NodeIdentityInput, initialize_saved_domain_objects
from app.object_graph.service import get_domain_binding_status
from test_domain_configuration import _draft


def api_draft():
    domain_yaml, chain_json = _draft()
    data = yaml.safe_load(domain_yaml)
    data['scoring_overrides_v2'] = {
        section: {key: 1.0 / len(keys) for key in keys}
        for section, keys in configuration.SCORING_OVERRIDES_V2_KEYS.items()}
    return yaml.safe_dump(data, allow_unicode=True), chain_json


@pytest.fixture
def world(tmp_path, monkeypatch):
    from app.object_graph import building, relations, views, cards
    from app.domains import initialization
    from app.data_history.stock_basic import upsert_stock_basic_records
    monkeypatch.setattr(connection, 'get_v2_db_path', lambda: tmp_path / 'objects.db')
    monkeypatch.setattr(catalog, 'get_project_root', lambda: tmp_path)
    monkeypatch.setattr(configuration, 'get_project_root', lambda: tmp_path)
    monkeypatch.setattr(initialization, 'get_project_root', lambda: tmp_path)
    chain = json.loads(_draft()[1])
    upsert_stock_basic_records([
        {'stock_code': node['a_share_tickers'][0], 'ts_code': node['a_share_tickers'][0] + '.SZ',
         'stock_name': node['stocks']['a_share'][0], 'exchange': 'SZSE'}
        for node in chain['layers'][2]['nodes']
    ], source_id='fixture', fetched_at='2026-10-24')
    calls = []

    def model(packet, attempt):
        calls.append(packet)
        same = next((c for c in packet['candidates'] if c['identity'] == packet['proposal']['identity']), None)
        return {'status': 'success', 'run_id': len(calls), 'content': json.dumps({
            'decision': 'same' if same else 'new', 'candidate_ref': same['ref'] if same else None,
            'reason': 'Fixture definition comparison', 'evidence_refs': ['P1']})}

    monkeypatch.setattr(resolution, '_run_model', model)
    monkeypatch.setattr(building, '_run_model', lambda packet: {
        'status': 'success', 'run_id': 100, 'content': json.dumps({'claims': [{
            'aspect': 'product', 'value': packet['identity']['definition'], 'scope': 'fixture object',
            'conditions': [], 'stance': 'affirmed', 'evidence_refs': [next(iter(packet['segments']))]}], 'note': 'fixture'})})
    monkeypatch.setattr(views.news_embedder, 'encode', lambda texts, **_: np.tile([1.0, 0.0], (len(texts), 1)))
    ensure_card = cards.ensure_card
    def card_model(task):
        return {'raw': json.dumps({'cards': [{'id': 'O1', 'definition': 'Fixture object',
            'business': [], 'limits': [], 'refs': list(task['packet']['objects'][0]['claims'])}]})}
    monkeypatch.setattr(cards, 'ensure_card', lambda oid: ensure_card(oid, transport=card_model))
    monkeypatch.setattr(relations, '_run_model', lambda packet: {
        'status': 'success', 'run_id': 101, 'content': json.dumps({'edges': [], 'note': 'No supplied relation evidence'})})
    return tmp_path, calls


def save(domain='demo_domain', transform=None):
    yaml_text, chain_text = _draft(domain)
    chain = json.loads(chain_text)
    if transform:
        transform(chain)
    return configuration.save_domain_draft(domain, yaml_text, json.dumps(chain))


def test_shared_contract_blocks_missing_input_before_saving(world):
    root, calls = world
    result = save(transform=lambda chain: chain['layers'][0]['nodes'][0].pop('object_identity'))
    assert not result['saved']
    assert any(i['code'] == 'OBJECT_IDENTITY_INPUT_INVALID' for i in result['issues'])
    assert not (root / 'config/domains/demo_domain.yaml').exists()
    assert not calls


@pytest.mark.parametrize('materials', [None, []])
def test_stable_proposal_requires_materials_before_save_or_dispatch(world, materials):
    root, calls = world
    def transform(chain):
        identity = chain['layers'][0]['nodes'][0]['object_identity']
        if materials is None:
            identity.pop('profile_materials')
        else:
            identity['profile_materials'] = materials
    result = save(transform=transform)
    assert not result['saved']
    assert any(i['code'] == 'OBJECT_IDENTITY_INPUT_INVALID' for i in result['issues'])
    assert not (root / 'config/domains/demo_domain.yaml').exists()
    assert not calls


def test_unresolved_group_may_have_no_materials(world):
    def transform(chain):
        identity = chain['layers'][0]['nodes'][0]['object_identity']
        identity.update(proposal=None, unresolved_reason='Research group has no stable object definition')
        identity.pop('profile_materials')
    assert save(transform=transform)['saved']


@pytest.mark.parametrize('mutation', [
    lambda value: value.update(object_id='model-must-not-create-ids'),
    lambda value: value['proposal'].update(evidence=[{'source_ref': 'invented'}]),
    lambda value: value['proposal'].update(identity={'definition': 'redundant', 'scope': 'test'}),
    lambda value: value.update(unresolved_reason='conflicts with proposed object'),
    lambda value: value['research_profile'].update(focus=[]),
    lambda value: value.update(role='structural_group'),
])
def test_contract_rejects_forged_ids_sources_incomplete_identity_and_profile(world, mutation):
    def transform(chain):
        mutation(chain['layers'][0]['nodes'][0]['object_identity'])
    result = save(transform=transform)
    assert not result['saved']
    assert any(i['code'] == 'OBJECT_IDENTITY_INPUT_INVALID' for i in result['issues'])


def test_saved_input_initializes_all_nodes_and_reuses_success(world):
    _, calls = world
    assert save()['saved']
    result = initialize_saved_domain_objects('demo_domain')
    assert result['status'] == 'passed'
    assert result['identity_readiness']['bound_nodes'] == 31
    assert len(calls) == 31
    assert all(p['proposal']['evidence'][0]['source_kind'] == 'domain_config' for p in calls)
    assert all(p['proposal']['evidence'][0]['source_ref'].endswith('#' + p['node_id']) for p in calls)
    assert initialize_saved_domain_objects('demo_domain')['llm_calls'] == 0
    assert len(calls) == 31


@pytest.mark.parametrize('mutation', ['unknown_code', 'wrong_exchange', 'wrong_name'])
def test_registry_mismatch_is_rejected_before_saving_or_model_calls(world, mutation):
    root, calls = world

    def transform(chain):
        node = chain['layers'][2]['nodes'][0]
        if mutation == 'unknown_code':
            node['a_share_tickers'] = ['999999']
            chain['stock_profiles'][0]['symbol'] = '999999.SZ'
        elif mutation == 'wrong_exchange':
            chain['stock_profiles'][0]['symbol'] = '010101.SH'
        else:
            node['stocks']['a_share'] = ['Another company']

    result = save(transform=transform)
    assert not result['saved']
    assert any(issue['code'] == 'STOCK_REGISTRY_MAPPING_INVALID' for issue in result['issues'])
    assert not (root / 'config/domains/demo_domain.yaml').exists()
    assert not calls


def test_missing_stock_master_is_not_created_by_preview(world, monkeypatch):
    root, calls = world
    missing = root / 'missing-master.db'
    monkeypatch.setattr(connection, 'get_v2_db_path', lambda: missing)
    yaml_text, chain_text = api_draft()
    result = configuration.validate_domain_draft('demo_domain', yaml_text, chain_text)
    assert not result['passed']
    assert any(issue['code'] == 'STOCK_REGISTRY_UNAVAILABLE' for issue in result['issues'])
    assert not missing.exists()
    assert not calls


def test_second_domain_reuses_same_objects_but_owns_its_profiles(world):
    assert save('first_domain')['saved']
    assert save('second_domain')['saved']
    assert initialize_saved_domain_objects('first_domain')['status'] == 'passed'
    assert initialize_saved_domain_objects('second_domain')['status'] == 'passed'
    conn = connection.get_conn()
    try:
        assert conn.execute('SELECT count(*) FROM standard_object_v2').fetchone()[0] == 31
        assert conn.execute('SELECT count(*) FROM domain_node_binding_v2').fetchone()[0] == 62
    finally:
        conn.close()


def test_insufficient_identity_stays_unresolved_not_a_fabricated_object(world):
    _, calls = world
    def transform(chain):
        value = chain['layers'][0]['nodes'][0]['object_identity']
        value.update(proposal=None, unresolved_reason='Research grouping, scope needs definition')
    assert save(transform=transform)['saved']
    result = initialize_saved_domain_objects('demo_domain')
    assert result['status'] == 'partial'
    assert len(result['unresolved']) == 1
    assert result['identity_readiness']['pending_nodes'] == 1
    assert len(calls) == 30


def test_only_explicit_structural_group_can_skip_identity_resolution(world):
    _, calls = world

    def transform(chain):
        value = chain['layers'][0]['nodes'][0]['object_identity']
        value.update(role='structural_group', proposal=None,
                     unresolved_reason='Explicit grouping, not an independent object')
        value.pop('profile_materials')

    assert save(transform=transform)['saved']
    result = initialize_saved_domain_objects('demo_domain')
    assert result['status'] == 'passed', result
    assert result['identity_readiness']['bound_nodes'] == 30
    assert result['identity_readiness']['structural_nodes'] == 1
    assert result['identity_readiness']['pending_nodes'] == 0
    assert len(calls) == 30


def test_entire_saved_contract_is_validated_before_model_dispatch(world):
    root, calls = world
    assert save()['saved']
    path = root / 'config/chains/demo_domain.json'
    chain = json.loads(path.read_text(encoding='utf-8'))
    chain['layers'][-1]['nodes'][-1].pop('object_identity')
    path.write_text(json.dumps(chain), encoding='utf-8')
    with pytest.raises(ValueError):
        initialize_saved_domain_objects('demo_domain')
    assert not calls


def client():
    from app.api.domains import router
    app = FastAPI()
    app.include_router(router)
    return TestClient(app)


@pytest.mark.parametrize('origin', ['direct_creation', 'reverse_discovery'])
def test_save_enqueues_pipeline_and_publishes_matching_network(world, monkeypatch, origin):
    from app.domains import creation
    from app.scheduler.runs import get_pipeline_run
    monkeypatch.setattr(creation, '_candidate_source_facts', lambda _: ({}, {
        'trigger_date': '2026-09-10', 'source_snapshot_ids': ['snapshot-test']}))
    yaml_text, chain_text = api_draft()
    response = client().post('/domains/config/save', json={
        'domain_id': 'demo_domain', 'domain_yaml': yaml_text, 'chain_json': chain_text,
        'origin_type': origin, 'source_candidate_id': 'candidate-test' if origin == 'reverse_discovery' else ''}).json()
    assert response['data']['saved'], response
    queued = response['data']['matching_network_initialization']
    assert queued['status'] == 'queued'
    run = get_pipeline_run(queued['run_id'])
    assert run['task_names'] == ['domain_object_identity_initialize', 'domain_object_profile_build', 'domain_object_graph_complete']
    assert run['config']['profile'] == 'domain_creation'
    assert run['run_type'] == 'domain_creation'
    assert run['summary']['domain_object_identity_initialize']['domains'][0]['config_hash'] == run['config']['object_identity_config_hash']
    assert run['status'] == 'succeeded'
    assert get_domain_binding_status('demo_domain')['status'] == 'ready'
    readiness = client().get('/domains/demo_domain/initialization-status').json()['data']['matching_network']
    assert readiness['status'] == 'ready', readiness
    assert readiness['network_id'] == run['summary']['domain_object_graph_complete']['network_id']
    assert catalog.load_domain_config('demo_domain')['origin']['type'] == origin
    # Losing an index must block GET readiness without repairing it or calling models.
    from app.object_graph import building, relations
    for module in (resolution, building, relations):
        monkeypatch.setattr(module, '_run_model', lambda *a, **kw: pytest.fail('readiness must be read-only'))
    conn = connection.get_conn()
    try:
        conn.execute('DELETE FROM object_facet_embedding_v2')
        conn.commit()
    finally:
        conn.close()
    readiness = client().get('/domains/demo_domain/initialization-status').json()['data']['matching_network']
    assert readiness['status'] == 'blocked', readiness
    assert 'index' in readiness['error_code'], readiness
    conn = connection.get_conn()
    try:
        assert conn.execute('SELECT count(*) FROM object_facet_embedding_v2').fetchone()[0] == 0
    finally:
        conn.close()


def test_queued_task_cannot_initialize_a_later_configuration(world, monkeypatch):
    from app.api import domains
    from app.scheduler.runs import execute_daily_run, get_pipeline_run
    root, calls = world
    monkeypatch.setattr(domains, 'execute_daily_run', lambda _: None)
    yaml_text, chain_text = api_draft()
    data = client().post('/domains/config/save', json={
        'domain_id': 'demo_domain', 'domain_yaml': yaml_text, 'chain_json': chain_text}).json()['data']
    path = root / 'config/chains/demo_domain.json'
    path.write_text(path.read_text(encoding='utf-8') + '\n', encoding='utf-8')
    run_id = data['matching_network_initialization']['run_id']
    with pytest.raises(ValueError, match='configuration_changed'):
        execute_daily_run(run_id)
    run = get_pipeline_run(run_id)
    assert run['status'] == 'failed'
    assert 'configuration_changed' in run['error_message']
    assert not calls


def test_profile_and_graph_stages_reject_a_changed_configuration(world, monkeypatch):
    from app.object_graph import building
    from app.object_graph.service import domain_context
    from app.scheduler import runs

    root, calls = world
    assert save()['saved']
    _, fingerprint = domain_context('demo_domain')
    path = root / 'config/chains/demo_domain.json'
    path.write_text(path.read_text(encoding='utf-8') + '\n', encoding='utf-8')
    monkeypatch.setattr(building, '_run_model', lambda *_: pytest.fail('changed config must not dispatch'))
    config = {'theme_domain_ids': ['demo_domain'], 'object_identity_config_hash': fingerprint}
    with pytest.raises(ValueError, match='configuration_changed'):
        runs._run_domain_object_profile_build(config)
    graph = runs._run_domain_object_graph_complete(config)
    assert graph['status'] == 'partial'
    assert graph['diagnostics'] == [{'stage': 'publication', 'code': 'configuration_changed'}]
    assert not calls


def test_retry_preserves_pinned_config_and_reuses_first_success(world, monkeypatch):
    from app.scheduler.runs import execute_daily_run, get_pipeline_run, retry_daily_run
    yaml_text, chain_text = api_draft()
    data = client().post('/domains/config/save', json={
        'domain_id': 'demo_domain', 'domain_yaml': yaml_text, 'chain_json': chain_text}).json()['data']
    first = get_pipeline_run(data['matching_network_initialization']['run_id'])
    repeated = retry_daily_run(first['run_id'])
    assert repeated['config']['object_identity_config_hash'] == first['config']['object_identity_config_hash']
    assert repeated['config']['max_retries'] == first['config']['max_retries'] == 0
    execute_daily_run(repeated['run_id'])
    result = get_pipeline_run(repeated['run_id'])
    assert result['status'] == 'succeeded'
    assert result['summary']['domain_object_identity_initialize']['llm_calls'] == 0


def test_duplicate_or_invalid_save_does_not_enqueue_another_task(world, monkeypatch):
    from app.api import domains
    assert save()['saved']
    monkeypatch.setattr(domains, 'create_daily_run', lambda **_: pytest.fail('must not enqueue'))
    yaml_text, chain_text = api_draft()
    data = client().post('/domains/config/save', json={
        'domain_id': 'demo_domain', 'domain_yaml': yaml_text, 'chain_json': chain_text}).json()['data']
    assert not data['saved']
    assert 'matching_network_initialization' not in data


def test_model_failure_keeps_saved_domain_and_pipeline_partial(world, monkeypatch):
    from app.scheduler.runs import get_pipeline_run
    monkeypatch.setattr(resolution, '_run_model', lambda *_: {'status': 'failed', 'error_category': 'authentication_failed'})
    yaml_text, chain_text = api_draft()
    data = client().post('/domains/config/save', json={
        'domain_id': 'demo_domain', 'domain_yaml': yaml_text, 'chain_json': chain_text}).json()['data']
    assert data['saved'], data
    assert get_pipeline_run(data['matching_network_initialization']['run_id'])['status'] == 'partial'
    assert catalog.load_domain_config('demo_domain')['domain_id'] == 'demo_domain'
    assert get_domain_binding_status('demo_domain')['bound_nodes'] == 0


def test_enqueue_failure_does_not_claim_domain_was_not_saved(world, monkeypatch):
    from app.api import domains
    monkeypatch.setattr(domains, 'create_daily_run', lambda **_: (_ for _ in ()).throw(RuntimeError('secret')))
    yaml_text, chain_text = api_draft()
    data = client().post('/domains/config/save', json={
        'domain_id': 'demo_domain', 'domain_yaml': yaml_text, 'chain_json': chain_text}).json()['data']
    assert data['saved'], data
    assert data['matching_network_initialization'] == {
        'status': 'failed', 'error': 'matching_network_task_enqueue_failed'}


def test_generation_and_repair_use_same_identity_contract():
    from app.domains.wizard import CHAIN_QUALITY_CODES, _CANONICAL_CHAIN_SCHEMA_RULES
    from app.object_graph.creation import IDENTITY_GENERATION_RULES
    assert IDENTITY_GENERATION_RULES in _CANONICAL_CHAIN_SCHEMA_RULES
    assert 'OBJECT_IDENTITY_INPUT_INVALID' in CHAIN_QUALITY_CODES
    assert '节点description' in IDENTITY_GENERATION_RULES
    assert '不能用映射公司的经营介绍代替' in IDENTITY_GENERATION_RULES
    assert '未核实的grade或market' in IDENTITY_GENERATION_RULES


@pytest.mark.parametrize('status', ['partial', 'blocked', 'failed'])
def test_graph_completion_failure_cannot_mark_pipeline_success(world, monkeypatch, status):
    from app.scheduler import runs

    diagnostic = {'stage': 'publication', 'code': 'fixture_graph_not_ready'}
    monkeypatch.setattr(runs, '_run_domain_object_graph_complete', lambda config: {
        'status': status, 'diagnostics': [diagnostic], 'llm_calls': 0})
    yaml_text, chain_text = api_draft()
    data = client().post('/domains/config/save', json={
        'domain_id': 'demo_domain', 'domain_yaml': yaml_text, 'chain_json': chain_text}).json()['data']
    run = runs.get_pipeline_run(data['matching_network_initialization']['run_id'])
    assert run['status'] == 'partial'
    assert run['summary'][runs.OBJECT_GRAPH_TASK]['diagnostics'] == [diagnostic]
    assert 'network_id' not in run['summary'][runs.OBJECT_GRAPH_TASK]


def test_domain_creation_profile_requires_pinned_single_domain(world):
    from app.scheduler import runs

    for domains, pin in [([], 'pin'), (['a', 'b'], 'pin'), (['a'], None), (['a'], ' ')]:
        with pytest.raises(ValueError, match='domain_creation_requires'):
            runs.create_daily_run(symbols=[], profile='domain_creation',
                                  theme_domain_ids=domains, object_identity_config_hash=pin)
    with pytest.raises(ValueError, match='domain_creation_requires'):
        runs.create_daily_run(symbols=[], full_market=True, profile='domain_creation',
                              theme_domain_ids=['a'], object_identity_config_hash='pin')


def test_daily_closeout_has_no_automatic_vault_hook():
    from app.scheduler import runs

    tasks = runs._resolve_pipeline_tasks(None, profile='daily_closeout')
    assert not any('vault' in task.lower() for task in tasks)


def test_creation_tasks_cannot_bypass_the_pinned_profile(world):
    from app.scheduler import runs

    for task in runs.DOMAIN_CREATION_TASKS:
        with pytest.raises(ValueError, match='domain_creation_tasks_require_domain_creation_profile'):
            runs.create_daily_run(symbols=[], task_names=[task],
                                  theme_domain_ids=['demo'], profile='legacy')


def test_domain_creation_stage_order_and_pin(world, monkeypatch):
    from app.scheduler import runs

    calls = []
    for task, name in [(runs.OBJECT_IDENTITY_TASK, '_run_domain_object_identity_initialize'),
                       (runs.OBJECT_PROFILE_TASK, '_run_domain_object_profile_build'),
                       (runs.OBJECT_GRAPH_TASK, '_run_domain_object_graph_complete')]:
        def handler(config, task=task):
            calls.append((task, config['object_identity_config_hash']))
            return {'status': 'passed'}
        monkeypatch.setattr(runs, name, handler)
    run = runs.create_daily_run(symbols=[], profile='domain_creation',
                                theme_domain_ids=['demo'], object_identity_config_hash='fixed-pin',
                                task_names=['quality_summary'])
    runs.execute_daily_run(run['run_id'])
    assert calls == [(task, 'fixed-pin') for task in runs.DOMAIN_CREATION_TASKS]


@pytest.mark.parametrize('mode', ['direct', 'reverse_discovery'])
def test_both_creation_origins_generate_yaml_then_identity_aware_chain(monkeypatch, mode, creation_stock_registry):
    from app.domains import wizard
    from app.object_graph.creation import IDENTITY_GENERATION_RULES
    from app.shared.llm.prompts.domain_wizard import extract_json_from_response, extract_yaml_from_response
    yaml_text, chain_text = api_draft()
    calls = []

    class Task:
        def __init__(self, **kwargs):
            self.data = kwargs

    class Router:
        def run_task(self, task):
            calls.append(task.data)
            content = f'```yaml\n{yaml_text}\n```' if len(calls) == 1 else f'```json\n{chain_text}\n```'
            return {'status': 'success', 'content': content}

    monkeypatch.setattr(wizard, 'load_shared_router', lambda: (Task, Router, str))
    monkeypatch.setattr(wizard, '_load_prompt_helpers', lambda: (
        lambda **kwargs: [{'role': 'user', 'content': kwargs['user_message']}],
        extract_json_from_response, extract_yaml_from_response))
    result = wizard.run_domain_wizard_chat('生成完整配置', requested_domain_id='demo_domain', creation_context={'mode': mode})
    assert result['ok']
    assert len(calls) == 2
    assert '本轮采用分步生成' in calls[0]['messages'][-1]['content']
    assert IDENTITY_GENERATION_RULES in calls[1]['messages'][-1]['content']
    assert '{"role":"object","research_profile"' in calls[1]['messages'][-1]['content']
    assert calls[1]['max_tokens'] == 32768
    assert not result['data']['chain_draft_error']
