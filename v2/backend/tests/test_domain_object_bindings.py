import json

from fastapi import FastAPI
from fastapi.testclient import TestClient
import pytest
import yaml

from app.db import connection
from app.domains import catalog
from app.api.object_graph import router
from app.object_graph.models import BindingDraft, ObjectDraft
from app.object_graph.repository import create_object, get_object
from app.object_graph.service import bind_node, get_node_binding, unbind_node


@pytest.fixture
def setup(tmp_path, monkeypatch):
    monkeypatch.setattr(connection, 'get_v2_db_path', lambda: tmp_path / 'objects.db')
    monkeypatch.setattr(catalog, 'get_project_root', lambda: tmp_path)
    (tmp_path / 'config/domains').mkdir(parents=True)
    (tmp_path / 'config/chains').mkdir()
    for domain in ('alpha', 'beta'):
        (tmp_path / f'config/domains/{domain}.yaml').write_text(yaml.safe_dump({
            'domain': {'id': domain, 'name': domain}, 'chains': [f'chains/{domain}.json']}), encoding='utf-8')
        (tmp_path / f'config/chains/{domain}.json').write_text(json.dumps({
            'chain_id': domain, 'layers': [{'layer': 0, 'nodes': [
                {'id': 'hbm', 'name': 'HBM', 'description': f'{domain} research perspective', 'parent': None}]}]}), encoding='utf-8')
    object_draft = ObjectDraft.model_validate({
        'kind': 'product_technology', 'name': 'HBM', 'definition': 'High bandwidth stacked DRAM',
        'identity': {'definition': 'stacked_dram', 'scope': 'high_bandwidth_memory'},
        'evidence': [{'source_kind': 'user_confirmation', 'source_ref': 'fixture/hbm', 'statement': 'Defined object'}],
    })
    obj = create_object(object_draft)['object']
    return tmp_path, obj, object_draft


def binding(domain, object_id):
    return BindingDraft.model_validate({
        'domain_id': domain, 'node_id': 'hbm', 'object_id': object_id,
        'research_profile': {'role': f'HBM in {domain}', 'focus': [f'{domain} research focus']},
        'reason': 'The node denotes the same product, with a different research perspective.',
        'evidence': [{'source_kind': 'domain_config', 'source_ref': f'config/chains/{domain}.json#hbm',
                      'statement': 'This node denotes the defined HBM object.'}],
    })


def test_two_domains_bind_one_object_without_losing_research_views(setup):
    _, obj, _ = setup
    a = bind_node(binding('alpha', obj['object_id']))
    b = bind_node(binding('beta', obj['object_id']))
    assert a['created'] and b['created']
    assert a['binding']['object_id'] == b['binding']['object_id']
    assert a['binding']['research_profile'] != b['binding']['research_profile']
    assert get_node_binding('alpha', 'hbm')['status'] == 'bound'
    assert not bind_node(binding('alpha', obj['object_id']))['created']


def test_unknown_node_or_object_cannot_bind(setup):
    _, obj, _ = setup
    with pytest.raises(ValueError, match='research_node_not_found'):
        bind_node(binding('alpha', obj['object_id']).model_copy(update={'node_id': 'missing'}))
    with pytest.raises(LookupError, match='standard_object_not_found'):
        bind_node(binding('alpha', 'obj_missing'))


def test_same_name_cannot_silently_replace_existing_binding(setup):
    _, obj, object_draft = setup
    bind_node(binding('alpha', obj['object_id']))
    other = create_object(object_draft.model_copy(update={'identity': {'definition': 'dram', 'scope': 'all'}}))['object']
    with pytest.raises(ValueError, match='active_binding_conflict'):
        bind_node(binding('alpha', other['object_id']))
    assert get_node_binding('alpha', 'hbm')['binding']['object_id'] == obj['object_id']


def test_unbinding_keeps_shared_object_and_other_domain(setup):
    _, obj, _ = setup
    bind_node(binding('alpha', obj['object_id']))
    bind_node(binding('beta', obj['object_id']))
    assert unbind_node('alpha', 'hbm')['changed']
    assert not unbind_node('alpha', 'hbm')['changed']
    assert get_node_binding('alpha', 'hbm')['status'] == 'unbound'
    assert get_node_binding('beta', 'hbm')['status'] == 'bound'
    assert get_object(obj['object_id']) is not None
    with connection.get_conn() as conn:
        assert conn.execute('SELECT COUNT(*) FROM domain_node_binding_v2').fetchone()[0] == 2


def test_configuration_change_exposes_stale_binding_instead_of_guessing(setup):
    root, obj, _ = setup
    bind_node(binding('alpha', obj['object_id']))
    path = root / 'config/chains/alpha.json'
    body = json.loads(path.read_text(encoding='utf-8'))
    body['layers'][0]['nodes'][0]['description'] = 'Different scope now'
    path.write_text(json.dumps(body), encoding='utf-8')
    assert get_node_binding('alpha', 'hbm')['status'] == 'stale'
    assert get_node_binding('alpha', 'hbm')['object'] is None
    with pytest.raises(ValueError, match='active_binding_conflict'):
        bind_node(binding('alpha', obj['object_id']))


def test_domain_paths_and_declared_identity_cannot_escape_registry(setup):
    root, obj, _ = setup
    with pytest.raises(ValueError, match='domain_id_invalid'):
        bind_node(binding('../alpha', obj['object_id']))
    path = root / 'config/domains/alpha.yaml'
    body = yaml.safe_load(path.read_text(encoding='utf-8'))
    body['domain']['id'] = 'beta'
    path.write_text(yaml.safe_dump(body), encoding='utf-8')
    with pytest.raises(ValueError, match='domain_identity_mismatch'):
        bind_node(binding('alpha', obj['object_id']))


def test_database_enforces_single_active_binding_and_protects_shared_object(setup):
    import sqlite3

    _, obj, _ = setup
    bind_node(binding('alpha', obj['object_id']))
    conn = connection.get_conn()
    try:
        with pytest.raises(sqlite3.IntegrityError):
            conn.execute('DELETE FROM standard_object_v2 WHERE object_id=?', (obj['object_id'],))
        conn.rollback()
        with pytest.raises(sqlite3.IntegrityError):
            conn.execute(
                'INSERT INTO domain_node_binding_v2 '
                '(binding_id,domain_id,node_id,object_id,config_hash,research_profile_json,reason,evidence_json,created_at) '
                "SELECT 'duplicate',domain_id,node_id,object_id,config_hash,research_profile_json,reason,evidence_json,created_at "
                'FROM domain_node_binding_v2')
        conn.rollback()
    finally:
        conn.close()


def test_unrelated_input_cannot_change_existing_profile_and_ended_binding_can_be_replaced(setup):
    _, obj, object_draft = setup
    bind_node(binding('alpha', obj['object_id']))
    modified = binding('alpha', obj['object_id']).model_copy(update={'reason': 'A different assertion'})
    with pytest.raises(ValueError, match='active_binding_conflict'):
        bind_node(modified)
    unbind_node('alpha', 'hbm')
    new = bind_node(binding('alpha', obj['object_id']))
    assert new['created'] and get_node_binding('alpha', 'hbm')['status'] == 'bound'


def test_schema_preserves_research_profile_in_chain_normalization(setup):
    root, _, _ = setup
    path = root / 'config/chains/alpha.json'
    body = json.loads(path.read_text(encoding='utf-8'))
    body['layers'][0]['nodes'][0]['research_profile'] = {'role': 'Research role', 'focus': ['Scope']}
    path.write_text(json.dumps(body), encoding='utf-8')
    assert catalog.flatten_chain_nodes(catalog.load_domain_chain('alpha'))[0]['raw_node']['research_profile']['role'] == 'Research role'


def test_backend_api_round_trip_and_conflict_status(setup):
    _, obj, object_draft = setup
    app = FastAPI()
    app.include_router(router, prefix='/api/v2')
    client = TestClient(app)
    reused = client.post('/api/v2/object-graph/objects', json=object_draft.model_dump())
    assert reused.status_code == 200 and not reused.json()['created']
    saved = client.post('/api/v2/object-graph/bindings', json=binding('alpha', obj['object_id']).model_dump())
    assert saved.status_code == 200
    got = client.get('/api/v2/object-graph/bindings', params={'domain_id': 'alpha', 'node_id': 'hbm'})
    assert got.status_code == 200 and got.json()['object']['object_id'] == obj['object_id']
    assert client.get('/api/v2/object-graph/objects/not-present').status_code == 404
    assert client.post('/api/v2/object-graph/objects', json={'name': 'anything'}).status_code == 422
    other = create_object(object_draft.model_copy(update={'identity': {'definition': 'other', 'scope': 'other'}}))['object']
    conflict = client.post('/api/v2/object-graph/bindings', json=binding('alpha', other['object_id']).model_dump())
    assert conflict.status_code == 409
    removed = client.delete('/api/v2/object-graph/bindings', params={'domain_id': 'alpha', 'node_id': 'hbm'})
    assert removed.status_code == 200 and removed.json()['changed']


def test_router_is_registered_in_real_application_without_switching_news_pipeline(setup):
    from app.main import create_app

    _, obj, _ = setup
    client = TestClient(create_app())
    response = client.get(f"/api/v2/object-graph/objects/{obj['object_id']}")
    assert response.status_code == 200 and response.json()['object_id'] == obj['object_id']
    assert client.get('/api/v2/health').status_code == 200
