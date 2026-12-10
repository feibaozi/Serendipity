from copy import deepcopy
from importlib import import_module
import json

from fastapi import FastAPI
from fastapi.testclient import TestClient
import numpy as np
import pytest

from app.api.object_graph import router
from app.db import connection
from app.object_graph.profiles import get_profile
from app.object_graph.views import index_profile
from app.object_graph.market_drivers import load_catalog, register_catalog
from app.object_graph.repository import create_object
from test_object_profiles import world, subject, claim, write as write_profile


def write(*args, **kwargs):
    result = write_profile(*args, **kwargs)
    from app.object_graph.cards import ensure_card
    def model(task):
        refs = list(task['packet']['objects'][0]['claims'])
        return {'raw': json.dumps({'cards': [{'id': 'O1', 'definition': 'Fixture object',
            'business': [], 'limits': [], 'refs': refs}]})}
    ensure_card(args[0], transport=model)
    return result


def module():
    return import_module('app.object_graph.network')


def request(subject, **changes):
    value = {'expected_network_id': None,
             'nodes': [{'id': subject, 'terminal': False}], 'edges': []}
    value.update(changes)
    return module().NetworkPublication.model_validate(value)


class Encoder:
    def encode(self, texts, **kwargs):
        return np.tile([1., 0.], (len(texts), 1))


def publish(subject):
    write(subject, claims=[claim()])
    conn = connection.get_conn()
    try:
        return module().publish_network(conn, request(subject))
    finally:
        conn.close()


def test_publication_reads_profiles_from_db_and_preserves_immutable_versions(subject):
    first = publish(subject)
    conn = connection.get_conn()
    try:
        repeated = module().publish_network(conn, request(subject))
        assert repeated['created'] is False
        assert first['snapshot'] == repeated['snapshot']
        manifest = json.loads(conn.execute('SELECT payload_json FROM matching_network_snapshot_v2').fetchone()[0])
        assert set(manifest) == {'graph', 'profile_versions', 'bindings'}
        assert {b['domain_id'] for b in manifest['bindings']} == {'alpha', 'beta'}
        old = deepcopy(first['snapshot'])
        write(subject, 1, [claim('Scientific accelerator memory')])
        with pytest.raises(ValueError, match='network_publication_conflict'):
            module().publish_network(conn, request(subject))
        second = module().publish_network(conn, request(subject,
            expected_network_id=old['network_id']))['snapshot']
        assert second['network_id'] != old['network_id']
        assert len(second['profiles'][subject]['claims']) == 2
        assert module().read_network(conn, old['network_id']) == old
    finally:
        conn.close()


def test_empty_business_profile_cannot_be_published_as_ready(subject):
    write(subject, claims=[])
    conn = connection.get_conn()
    try:
        with pytest.raises(ValueError, match='network_business_materials_missing'):
            module().publish_network(conn, request(subject))
        assert conn.execute('SELECT COUNT(*) FROM matching_network_snapshot_v2').fetchone()[0] == 0
    finally:
        conn.close()


def test_runtime_requires_index_and_rejects_stale_profiles_or_config(subject, world):
    first = publish(subject)['snapshot']
    conn = connection.get_conn()
    try:
        with pytest.raises(ValueError, match='network_index_not_ready'):
            module().prepare_runtime(conn, tagger=lambda _: [])
        index_profile(subject, embedder=Encoder())
        register_catalog(conn, load_catalog())
        conn.commit()
        runtime = module().prepare_runtime(conn, tagger=lambda _: [])
        assert runtime['network_id'] == first['network_id']
        assert runtime['profiles'] == first['profiles']
        assert runtime['index'].index_hash
        root, _ = world
        path = root / 'config/domains/alpha.yaml'
        path.write_text(path.read_text() + '\n# edited scope\n', encoding='utf-8')
        with pytest.raises(ValueError, match='network_binding_stale'):
            module().validate_current(conn, first)
    finally:
        conn.close()


def test_new_profile_cannot_silently_replace_runtime_snapshot(subject):
    first = publish(subject)['snapshot']
    write(subject, 1, [claim('New application')])
    conn = connection.get_conn()
    try:
        with pytest.raises(ValueError, match='network_profile_stale'):
            module().validate_current(conn, first)
    finally:
        conn.close()


def test_identity_change_requires_profile_update_before_republication(subject):
    publish(subject)
    conn = connection.get_conn()
    try:
        conn.execute('UPDATE standard_object_v2 SET aliases_json=? WHERE object_id=?',
                     ('["New alias"]', subject))
        conn.commit()
        with pytest.raises(ValueError, match='network_profile_identity_stale'):
            module().publish_network(conn, request(subject))
    finally:
        conn.close()


def test_no_snapshot_and_corrupt_snapshot_are_not_replaced_by_experiment_data(subject):
    conn = connection.get_conn()
    try:
        with pytest.raises(LookupError, match='matching_network_not_published'):
            module().prepare_runtime(conn, tagger=lambda _: [])
    finally:
        conn.close()
    first = publish(subject)['snapshot']
    conn = connection.get_conn()
    try:
        conn.execute("UPDATE matching_network_snapshot_v2 SET payload_json=json_set(payload_json,'$.graph',json('{}'))")
        conn.commit()
        with pytest.raises(ValueError, match='matching_network_snapshot_changed'):
            module().read_network(conn, first['network_id'])
    finally:
        conn.close()


def test_edge_support_and_terminal_topology_are_validated(subject):
    write(subject, claims=[claim()])
    conn = connection.get_conn()
    try:
        unsupported = {'id':'loop', 'source':subject, 'target':subject, 'kind':'horizontal',
            'mechanism':'related business', 'condition':'when exposed',
            'evidence_refs':[{'object_id':subject, 'claim_id':'invented'}]}
        with pytest.raises(ValueError, match='network_edge_reference_invalid'):
            module().publish_network(conn, request(subject, edges=[unsupported]))
        with pytest.raises(ValueError, match='network_terminal_requires_organization'):
            module().publish_network(conn, request(subject, nodes=[{'id':subject, 'terminal':True}]))
        assert conn.execute('SELECT COUNT(*) FROM matching_network_snapshot_v2').fetchone()[0] == 0
    finally:
        conn.close()


def test_registered_api_publishes_and_reads_without_profile_payload_injection(subject):
    write(subject, claims=[claim()])
    app = FastAPI()
    app.include_router(router)
    client = TestClient(app)
    value = request(subject).model_dump()
    first = client.post('/object-graph/network', json=value)
    assert first.status_code == 200
    response = client.get('/object-graph/network')
    assert response.status_code == 200
    assert response.json() == first.json()['snapshot']
    assert client.post('/object-graph/network', json={**value, 'profiles': {}}).status_code == 422


def test_caller_cannot_mutate_a_published_scope_while_keeping_its_id(subject):
    snapshot = publish(subject)['snapshot']
    snapshot['graph']['profiles'][0]['terminal'] = True
    conn = connection.get_conn()
    try:
        with pytest.raises(ValueError, match='matching_network_scope_changed'):
            module().validate_current(conn, snapshot)
    finally:
        conn.close()


@pytest.mark.parametrize('condition', ['when applicable', ''])
def test_horizontal_feedback_is_legal_but_vertical_cycle_is_rejected(subject, world, condition):
    _, draft = world
    other = create_object(draft.model_copy(update={'name':'Other product',
        'identity':{'definition':'other_product', 'scope':'different'}}))['object']['object_id']
    write(subject, claims=[claim()])
    write(other, claims=[claim('Other product input')])
    cid = get_profile(subject)['content']['claims'][0]['claim_id']
    evidence = [{'object_id':subject, 'claim_id':cid},
                {'object_id':other, 'claim_id':get_profile(other)['content']['claims'][0]['claim_id']}]
    nodes = [{'id':oid, 'terminal':False} for oid in (subject,other)]
    edges = [{'id':eid, 'source':source, 'target':target, 'kind':'vertical',
        'mechanism':'fixture relation', 'condition':condition, 'evidence_refs':evidence}
        for eid,source,target in [('ab',subject,other),('ba',other,subject)]]
    conn = connection.get_conn()
    try:
        with pytest.raises(ValueError, match='vertical_cycle'):
            module().publish_network(conn, request(subject, nodes=nodes, edges=edges))
        for edge in edges:
            edge['kind'] = 'horizontal'
        result = module().publish_network(conn, request(subject, nodes=nodes, edges=edges))
        assert len(result['snapshot']['graph']['edges']) == 2
    finally:
        conn.close()


def test_weight_role_cannot_be_published_as_an_ordinary_ab_target(subject):
    catalog = load_catalog()
    conn = connection.get_conn()
    try:
        ids = register_catalog(conn, catalog)
        conn.commit()
        weight = ids[catalog.drivers[0].key]
        write(subject, claims=[claim()])
        write(weight, claims=[claim('Shared driver only')])
        nodes = [{'id':oid, 'terminal':False} for oid in (subject,weight)]
        with pytest.raises(ValueError, match='shared_driver_in_targeted_network'):
            module().publish_network(conn, request(subject, nodes=nodes))
    finally:
        conn.close()


@pytest.mark.parametrize(('field', 'value'), [('source', 'x' * 161),
    ('mechanism', ''), ('mechanism', '   '), ('mechanism', 'x' * 8001),
    ('condition', 'x' * 8001)])
def test_relation_proposal_preserves_publication_field_constraints(field, value):
    from app.object_graph.relations import RelationProposal
    payload = {'source': 'source', 'target': 'target', 'kind': 'horizontal',
               'mechanism': 'Given business transmission', 'condition': '',
               'evidence_refs': [{'object_id': 'source', 'claim_id': 'one'},
                                 {'object_id': 'target', 'claim_id': 'two'}]}
    payload[field] = value
    with pytest.raises(ValueError):
        RelationProposal.model_validate(payload)
