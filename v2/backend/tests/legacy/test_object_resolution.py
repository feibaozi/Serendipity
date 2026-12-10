import json
from concurrent.futures import ThreadPoolExecutor
from threading import Event

from fastapi import FastAPI
from fastapi.testclient import TestClient
import pytest
import yaml

from app.api.object_graph import router
from app.db import connection
from app.domains import catalog
from app.object_graph.models import ObjectDraft, ResearchProfile
from app.object_graph.repository import create_object
from app.object_graph.resolution import DomainResolutionRequest, ResolutionRequest, initialize_domain_objects, prepare_resolution, resolve_node
from app.object_graph.service import get_domain_binding_status, get_node_binding, unbind_node


@pytest.fixture
def world(tmp_path, monkeypatch):
    monkeypatch.setattr(connection, 'get_v2_db_path', lambda: tmp_path / 'objects.db')
    monkeypatch.setattr(catalog, 'get_project_root', lambda: tmp_path)
    (tmp_path / 'config/domains').mkdir(parents=True)
    (tmp_path / 'config/chains').mkdir()
    for domain in ('alpha', 'beta'):
        (tmp_path / f'config/domains/{domain}.yaml').write_text(yaml.safe_dump({
            'domain': {'id': domain, 'name': domain}, 'chains': [f'chains/{domain}.json']}), encoding='utf-8')
        (tmp_path / f'config/chains/{domain}.json').write_text(json.dumps({
            'chain_id': domain, 'layers': [{'layer': 0, 'nodes': [
                {'id': 'memory', 'name': 'Memory', 'description': f'{domain} scope', 'parent': None}]}]}), encoding='utf-8')
    draft = ObjectDraft.model_validate({
        'kind': 'product_technology', 'name': 'HBM', 'definition': 'High bandwidth stacked DRAM',
        'identity': {'definition': 'stacked_dram', 'scope': 'high_bandwidth_memory'},
        'evidence': [{'source_kind': 'user_confirmation', 'source_ref': 'fixture/hbm', 'statement': 'Product definition'}],
    })
    return tmp_path, draft


def request(draft, domain='alpha'):
    return ResolutionRequest(domain_id=domain, node_id='memory', proposal=draft,
                             research_profile=ResearchProfile(role=f'Memory in {domain}', focus=[domain]))


def answer(decision='same', ref='C1', **changes):
    return json.dumps({'decision': decision, 'candidate_ref': ref, 'reason': 'The supplied definitions identify the same product.',
                       'evidence_refs': ['P1'], **changes})


def model(monkeypatch, responses):
    from app.object_graph import resolution
    calls = []
    iterator = iter(responses)

    def run(packet, attempt):
        calls.append((packet, attempt))
        response = next(iterator)
        if callable(response):
            response = response(packet, attempt)
        return response if isinstance(response, dict) else {
            'status': 'success', 'content': response, 'model': 'fixture-model', 'run_id': len(calls)}

    monkeypatch.setattr(resolution, '_run_model', run)
    return calls


def test_candidate_retrieval_keeps_same_name_different_scopes_and_does_not_decide(world):
    _, draft = world
    one = create_object(draft)['object']
    two = create_object(draft.model_copy(update={'identity': {'definition': 'dram', 'scope': 'all'}}))['object']
    packet = prepare_resolution(request(draft))
    assert {item['object_id'] for item in packet['candidates']} == {one['object_id'], two['object_id']}
    assert packet['candidate_search_complete'] is True
    assert get_node_binding('alpha', 'memory')['status'] == 'unbound'


def test_semantic_same_reuses_object_and_repeated_request_does_not_call_model(world, monkeypatch):
    _, draft = world
    original = create_object(draft)['object']
    calls = model(monkeypatch, [answer()])
    resolved = resolve_node(request(draft))
    assert resolved['status'] == 'bound' and resolved['object_id'] == original['object_id']
    repeated = resolve_node(request(draft))
    assert repeated['llm_calls'] == 0 and len(calls) == 1
    assert get_node_binding('alpha', 'memory')['status'] == 'bound'


def revise_unrelated(root):
    path = root / 'config/chains/alpha.json'
    content = json.loads(path.read_text())
    content['revision_note'] = 'Other configuration content changed'
    path.write_text(json.dumps(content), encoding='utf-8')


def test_unchanged_semantic_binding_renews_after_config_revision_without_rejudgment(world, monkeypatch):
    root, draft = world
    obj = create_object(draft)['object']
    alias = draft.model_copy(update={'identity': {'definition': 'equivalent_alias', 'scope': 'equivalent_scope'}})
    calls = model(monkeypatch, [answer(), answer()])
    first = resolve_node(request(alias))
    resolve_node(request(draft, 'beta'))
    old = get_node_binding('alpha', 'memory')['binding']
    beta = get_node_binding('beta', 'memory')['binding']
    with connection.get_conn() as conn:
        proof = dict(conn.execute('SELECT * FROM object_identity_resolution_v2 WHERE resolution_id=?', (first['resolution_id'],)).fetchone())
    revise_unrelated(root)
    assert get_node_binding('alpha', 'memory')['status'] == 'stale'
    refreshed = resolve_node(request(alias))
    assert refreshed['status'] == 'bound' and refreshed['llm_calls'] == 0
    assert refreshed['resolution_id'] == first['resolution_id']
    current = get_node_binding('alpha', 'memory')['binding']
    assert current['binding_id'] != old['binding_id'] and current['config_hash'] != old['config_hash']
    assert current['object_id'] == obj['object_id'] and current['evidence'] == old['evidence']
    assert get_node_binding('beta', 'memory')['binding'] == beta
    assert resolve_node(request(alias))['llm_calls'] == 0 and len(calls) == 2
    with connection.get_conn() as conn:
        ended = dict(conn.execute('SELECT * FROM domain_node_binding_v2 WHERE binding_id=?', (old['binding_id'],)).fetchone())
        assert ended['ended_at'] and ended['config_hash'] == old['config_hash']
        assert dict(conn.execute('SELECT * FROM object_identity_resolution_v2 WHERE resolution_id=?', (first['resolution_id'],)).fetchone()) == proof


@pytest.mark.parametrize('decision', ['same', 'new'])
def test_revision_uses_admission_normalization_for_selected_node_evidence(world, monkeypatch, decision):
    root, draft = world
    path = root / 'config/chains/alpha.json'
    content = json.loads(path.read_text())
    content['layers'][0]['nodes'][0]['description'] = ''
    path.write_text(json.dumps(content), encoding='utf-8')
    if decision == 'same':
        create_object(draft)
    calls = model(monkeypatch, [answer(decision, 'C1' if decision == 'same' else None, evidence_refs=['N1', 'P1'])])
    first = resolve_node(request(draft))
    old = get_node_binding('alpha', 'memory')['binding']
    assert old['evidence'][0]['statement'] == 'Memory:'
    with connection.get_conn() as conn:
        proof = dict(conn.execute('SELECT * FROM object_identity_resolution_v2 WHERE resolution_id=?',
                                 (first['resolution_id'],)).fetchone())
    assert json.loads(proof['request_json'])['evidence']['N1']['statement'] == 'Memory: '
    revise_unrelated(root)
    renewed = resolve_node(request(draft))
    assert renewed['status'] == 'bound' and renewed['llm_calls'] == 0 and len(calls) == 1
    current = get_node_binding('alpha', 'memory')['binding']
    assert current['binding_id'] != old['binding_id'] and current['evidence'] == old['evidence']
    with connection.get_conn() as conn:
        assert dict(conn.execute('SELECT * FROM object_identity_resolution_v2 WHERE resolution_id=?',
                                 (first['resolution_id'],)).fetchone()) == proof


@pytest.mark.parametrize('field', ['name', 'description', 'parent', 'proposal', 'research', 'evidence'])
def test_revision_never_reuses_a_changed_identity_context(world, monkeypatch, field):
    root, draft = world
    calls = model(monkeypatch, [answer('new', None)])
    resolve_node(request(draft))
    revise_unrelated(root)
    current = request(draft)
    if field in {'name', 'description', 'parent'}:
        path = root / 'config/chains/alpha.json'
        content = json.loads(path.read_text())
        node = content['layers'][0]['nodes'][0]
        if field == 'parent':
            node['parent'] = 'newparent'
            content['layers'] = [{'layer': 0, 'nodes': [{'id': 'newparent', 'name': 'Parent'}]},
                                 {'layer': 1, 'nodes': [node]}]
        else:
            node[field] = 'A changed context'
        path.write_text(json.dumps(content), encoding='utf-8')
    elif field == 'proposal':
        current.proposal = draft.model_copy(update={'definition': 'Another object meaning'})
    elif field == 'research':
        current.research_profile = ResearchProfile(role='Different view', focus=['changed'])
    else:
        current.proposal = draft.model_copy(deep=True)
        current.proposal.evidence[0].statement = 'Different supporting material'
    with pytest.raises(ValueError, match='active_binding_conflict'):
        resolve_node(current)
    assert len(calls) == 1
    assert get_node_binding('alpha', 'memory')['status'] == 'stale'


def test_revision_renewal_rolls_back_when_files_change_during_binding(world, monkeypatch):
    from app.object_graph import resolution
    root, draft = world
    model(monkeypatch, [answer('new', None)])
    resolve_node(request(draft))
    old = get_node_binding('alpha', 'memory')['binding']
    revise_unrelated(root)
    original = resolution.bind_in_transaction
    def race(conn, binding, fingerprint):
        value = original(conn, binding, fingerprint)
        path = root / 'config/domains/alpha.yaml'
        path.write_text(path.read_text() + '\nchanged_during_binding: true\n', encoding='utf-8')
        return value
    monkeypatch.setattr(resolution, 'bind_in_transaction', race)
    with pytest.raises(ValueError, match='configuration_changed'):
        resolve_node(request(draft))
    assert get_node_binding('alpha', 'memory')['binding']['binding_id'] == old['binding_id']
    with connection.get_conn() as conn:
        assert conn.execute('SELECT ended_at FROM domain_node_binding_v2 WHERE binding_id=?', (old['binding_id'],)).fetchone()[0] is None


def test_revision_does_not_invent_proof_for_a_manual_binding(world, monkeypatch):
    from app.object_graph.models import BindingDraft
    from app.object_graph.service import bind_node
    root, draft = world
    obj = create_object(draft)['object']
    bind_node(BindingDraft(domain_id='alpha', node_id='memory', object_id=obj['object_id'],
        research_profile=request(draft).research_profile, reason='manual confirmation', evidence=draft.evidence))
    revise_unrelated(root)
    calls = model(monkeypatch, [])
    with pytest.raises(ValueError, match='active_binding_conflict'):
        resolve_node(request(draft))
    assert not calls


def test_new_and_ambiguous_have_different_side_effects(world, monkeypatch):
    _, draft = world
    calls = model(monkeypatch, [answer('ambiguous', None), answer('new', None)])
    first = resolve_node(request(draft))
    assert first['status'] == 'ambiguous'
    assert get_node_binding('alpha', 'memory')['status'] == 'unbound'
    assert resolve_node(request(draft))['llm_calls'] == 0
    second = resolve_node(request(draft, 'beta'))
    assert second['status'] == 'bound' and len(calls) == 2
    with connection.get_conn() as conn:
        assert conn.execute('SELECT COUNT(*) FROM standard_object_v2').fetchone()[0] == 1


@pytest.mark.parametrize('invalid', [
    answer(ref='invented'), answer(evidence_refs=['not-supplied']),
    answer('new', 'C1'), answer(decision='merge_everything'),
])
def test_invalid_decisions_never_create_objects_or_bindings(world, monkeypatch, invalid):
    _, draft = world
    calls = model(monkeypatch, [invalid, invalid])
    result = resolve_node(request(draft))
    assert result['status'] == 'failed'
    assert len(calls) <= 2
    assert get_node_binding('alpha', 'memory')['status'] == 'unbound'
    with connection.get_conn() as conn:
        assert conn.execute('SELECT COUNT(*) FROM standard_object_v2').fetchone()[0] == 0


def test_only_format_failure_gets_one_immediate_reanswer(world, monkeypatch):
    _, draft = world
    calls = model(monkeypatch, ['not-json', answer('new', None)])
    result = resolve_node(request(draft))
    assert result['status'] == 'bound' and len(calls) == 2
    assert [attempt for _, attempt in calls] == [1, 2]


def test_complete_json_fence_is_presentation_not_a_reason_to_repeat_model(world, monkeypatch):
    _, draft = world
    calls = model(monkeypatch, ['\n```json\n' + answer('new', None) + '\n```\n'])
    result = resolve_node(request(draft))
    assert result['status'] == 'bound' and len(calls) == 1


@pytest.mark.parametrize('raw', [
    'Here is my answer: ' + answer('new', None),
    '{"decision":"same","decision":"new","candidate_ref":null,"reason":"x","evidence_refs":["P1"]}',
    '```json\n' + answer('new', None) + '\n```\nExtra text',
])
def test_prose_and_duplicate_keys_are_not_repaired(world, monkeypatch, raw):
    _, draft = world
    model(monkeypatch, [raw, raw])
    assert resolve_node(request(draft))['status'] == 'failed'
    assert get_node_binding('alpha', 'memory')['status'] == 'unbound'


def test_provider_failure_is_not_ambiguity_and_manual_retry_can_recover(world, monkeypatch):
    _, draft = world
    calls = model(monkeypatch, [{'status': 'failed', 'error_category': 'timeout'}, answer('new', None)])
    first = resolve_node(request(draft))
    assert first['status'] == 'failed' and len(calls) == 1
    assert resolve_node(request(draft))['status'] == 'bound'
    assert len(calls) == 2


def test_node_change_during_model_call_does_not_write_object_or_binding(world, monkeypatch):
    root, draft = world

    def change(packet, attempt):
        path = root / 'config/chains/alpha.json'
        body = json.loads(path.read_text())
        body['layers'][0]['nodes'][0]['description'] = 'A different identity scope'
        path.write_text(json.dumps(body))
        return answer('new', None)

    model(monkeypatch, [change])
    assert resolve_node(request(draft))['error'] == 'configuration_changed'
    assert get_node_binding('alpha', 'memory')['status'] == 'unbound'
    with connection.get_conn() as conn:
        assert conn.execute('SELECT COUNT(*) FROM standard_object_v2').fetchone()[0] == 0


def test_registry_change_during_call_requires_new_candidate_check(world, monkeypatch):
    _, draft = world

    def change(packet, attempt):
        create_object(draft)
        return answer('new', None)

    model(monkeypatch, [change])
    assert resolve_node(request(draft))['error'] == 'catalog_changed'
    assert get_node_binding('alpha', 'memory')['status'] == 'unbound'


def test_concurrent_requests_have_one_model_owner(world, monkeypatch):
    _, draft = world
    entered, resume = Event(), Event()

    def delayed(packet, attempt):
        entered.set()
        assert resume.wait(10)
        return answer('new', None)

    calls = model(monkeypatch, [delayed])
    connection.init_db()
    with ThreadPoolExecutor(max_workers=2) as pool:
        first = pool.submit(resolve_node, request(draft))
        assert entered.wait(10)
        second = resolve_node(request(draft))
        resume.set()
        assert first.result()['status'] == 'bound'
    assert second['status'] == 'running' and second['llm_calls'] == 0 and len(calls) == 1


def test_foreign_registry_identity_cannot_be_overridden_by_same(world, monkeypatch):
    _, draft = world
    old = draft.model_copy(update={'kind': 'organization', 'identity': {
        'registry': 'official', 'registry_id': '0001', 'jurisdiction': 'CN'}})
    create_object(old)
    new = old.model_copy(update={'identity': old.identity | {'registry_id': '0002'}})
    calls = model(monkeypatch, [answer()])
    result = resolve_node(request(new))
    assert result['status'] == 'failed' and result['error'] == 'identity_conflict'
    assert len(calls) == 1 and get_node_binding('alpha', 'memory')['status'] == 'unbound'


def test_resolution_api_returns_history_and_errors_without_llm_on_read(world, monkeypatch):
    _, draft = world
    calls = model(monkeypatch, [answer('new', None)])
    app = FastAPI()
    app.include_router(router, prefix='/api/v2')
    client = TestClient(app)
    response = client.post('/api/v2/object-graph/resolutions', json=request(draft).model_dump())
    assert response.status_code == 200 and response.json()['status'] == 'bound'
    read = client.get('/api/v2/object-graph/resolutions/' + response.json()['resolution_id'])
    assert read.status_code == 200 and read.json()['status'] == 'succeeded' and len(calls) == 1


def test_semantically_equivalent_different_identity_words_reuse_previous_result(world, monkeypatch):
    _, draft = world
    original = create_object(draft)['object']
    alternative = draft.model_copy(update={'name': 'High bandwidth memory', 'identity': {
        'definition': 'high_bandwidth_stacked_dram', 'scope': 'hbm_products'}})
    calls = model(monkeypatch, [answer()])
    resolved = resolve_node(request(alternative))
    assert resolved['object_id'] == original['object_id']
    assert resolve_node(request(alternative))['llm_calls'] == 0 and len(calls) == 1


def test_accepted_input_does_not_hide_a_different_new_proposal(world, monkeypatch):
    _, draft = world
    model(monkeypatch, [answer('new', None)])
    resolve_node(request(draft))
    changed = draft.model_copy(update={'identity': {'definition': 'not_hbm', 'scope': 'all_memory'}})
    with pytest.raises(ValueError, match='active_binding_conflict'):
        resolve_node(request(changed))


def test_cached_same_decision_rebinds_after_explicit_unbind_without_llm(world, monkeypatch):
    _, draft = world
    create_object(draft)
    calls = model(monkeypatch, [answer()])
    first = resolve_node(request(draft))
    unbind_node('alpha', 'memory')
    assert get_node_binding('alpha', 'memory')['status'] == 'unbound'
    again = resolve_node(request(draft))
    assert again['status'] == 'bound' and again['llm_calls'] == 0 and len(calls) == 1
    assert get_node_binding('alpha', 'memory')['binding']['object_id'] == first['object_id']


def test_model_output_without_audited_run_id_cannot_bind(world, monkeypatch):
    _, draft = world
    calls = model(monkeypatch, [{'status': 'success', 'content': answer('new', None)}])
    result = resolve_node(request(draft))
    assert result['status'] == 'failed' and result['error'] == 'model_run_missing' and len(calls) == 1


def test_candidate_budget_failure_does_not_silently_drop_objects(world, monkeypatch):
    from dataclasses import replace
    from app.object_graph import resolution

    _, draft = world
    create_object(draft)
    contract = resolution.get_prompt_contract(resolution.TASK)
    monkeypatch.setattr(resolution, 'get_prompt_contract', lambda _: replace(contract, max_text_chars=100))
    calls = model(monkeypatch, [])
    with pytest.raises(ValueError, match='identity_input_too_large_no_candidates_dropped'):
        resolve_node(request(draft))
    assert not calls and get_node_binding('alpha', 'memory')['status'] == 'unbound'


def test_domain_batch_is_idempotent_and_does_not_claim_full_graph_readiness(world, monkeypatch):
    _, draft = world
    calls = model(monkeypatch, [answer('new', None)])
    payload = DomainResolutionRequest(domain_id='alpha', nodes=[{
        'node_id': 'memory', 'proposal': draft, 'research_profile': request(draft).research_profile}])
    first = initialize_domain_objects(payload)
    assert first['status'] == 'ready' and first['identity_readiness']['bound_nodes'] == 1
    assert 'graph_ready' not in first
    assert initialize_domain_objects(payload)['llm_calls'] == 0 and len(calls) == 1


def test_missing_and_unknown_nodes_do_not_invoke_llm(world, monkeypatch):
    _, draft = world
    calls = model(monkeypatch, [])
    assert get_domain_binding_status('alpha')['bound_nodes'] == 0
    payload = DomainResolutionRequest(domain_id='alpha', nodes=[{
        'node_id': 'unknown', 'proposal': draft, 'research_profile': request(draft).research_profile}])
    with pytest.raises(ValueError, match='research_node_not_found'):
        initialize_domain_objects(payload)
    assert not calls


def test_model_adapter_binds_distinct_prompt_and_routing_without_provider_request(world, monkeypatch):
    from app.llm.prompts import get_prompt_contract
    from app.object_graph import resolution
    from app.shared.llm.task_router import LLMTask

    _, draft = world
    captured = []

    class Router:
        def run_task(self, task):
            captured.append(task)
            return {'status': 'success', 'content': answer('new', None), 'run_id': 10, 'model': 'fixture'}

    monkeypatch.setattr(resolution, 'load_shared_router', lambda: (LLMTask, Router, None))
    assert resolve_node(request(draft))['status'] == 'bound'
    task = captured[0]
    assert task.task_type == 'object_identity_resolve_v1'
    assert task.prompt_version == get_prompt_contract(task.task_type).prompt_version
    assert task.messages[0]['content'] == get_prompt_contract(task.task_type).system_prompt
    assert json.loads(task.messages[1]['content'])['attempt'] == 1
    assert task.metadata['response_format'] == {'type': 'json_object'}


def test_identity_task_has_eligible_configured_slots():
    from pathlib import Path
    config = yaml.safe_load((Path(__file__).resolve().parents[3] / 'config/llm_routing.yaml').read_text(encoding='utf-8'))
    assert all('object_identity_resolve_v1' in rule['tasks'] for rule in config['routing'])
    runtime = config['llm_runtime']
    slots = {slot['slot_id']: slot for slot in runtime['key_slots']}
    for name in runtime['task_preferences']['object_identity_resolve_v1']['preferred_slots']:
        assert 'object_identity_resolve_v1' in slots[name]['task_types']


def test_existing_initialization_reports_identity_without_model_calls(world, monkeypatch):
    from app.domains.initialization import get_domain_initialization_status

    _, draft = world
    connection.init_db()
    calls = model(monkeypatch, [answer('new', None)])
    assert get_domain_initialization_status('alpha')['object_identity']['bound_nodes'] == 0
    resolve_node(request(draft))
    status = get_domain_initialization_status('alpha')
    assert status['object_identity']['status'] == 'ready' and len(calls) == 1
    assert status['object_identity']['llm_calls'] == 0


def test_batch_initialization_api_uses_same_resolution_service(world, monkeypatch):
    _, draft = world
    calls = model(monkeypatch, [answer('new', None)])
    app = FastAPI()
    app.include_router(router, prefix='/api/v2')
    client = TestClient(app)
    payload = {'domain_id': 'alpha', 'nodes': [request(draft).model_dump(exclude={'domain_id'})]}
    assert client.post('/api/v2/object-graph/initialize', json=payload).json()['status'] == 'ready'
    assert client.get('/api/v2/object-graph/readiness', params={'domain_id': 'alpha'}).json()['bound_nodes'] == 1
    assert len(calls) == 1
