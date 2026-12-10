import sqlite3
import json

import pytest
from app.api.workbench import matching_snapshot, project_graph, read_connection, project_chain, chain_views
from app.news_policy.traversal import digest


def test_projection_preserves_ids_directions_and_drops_full_profiles():
    profiles = {key: {'identity': {'name': 'same', 'definition': key, 'kind': 'product'},
                       'claims': ['not sent']} for key in ('a', 'b')}
    graph = {'profiles': [{'id': 'a', 'terminal': False}, {'id': 'b', 'terminal': False}],
             'edges': [dict(id='e', source='a', target='b', kind='horizontal', mechanism='m', condition='if', evidence_refs=['hidden'])]}
    result = project_graph(graph, profiles, [])
    assert [n['id'] for n in result['nodes']] == ['a', 'b']
    assert result['edges'][0]['source'] == 'a'
    assert 'claims' not in str(result)
    assert 'evidence_refs' not in result['edges'][0]


def test_historical_mapping_requires_exact_profile_and_graph():
    conn = sqlite3.connect(':memory:'); conn.row_factory = sqlite3.Row
    conn.execute('CREATE TABLE matching_network_snapshot_v2 (revision INTEGER, network_id TEXT, payload_json TEXT)')
    profile = {'identity': {'name': 'old'}}
    network = {'graph': {'profiles': [], 'edges': []}, 'profiles': {'a': {'object_id': 'a', **profile}}}
    payload = {'graph': network['graph'], 'profile_versions': {'a': {'profile_hash': digest(profile), 'version': 1}},
               'bindings': [{'domain_id': 'd', 'node_id': 'n', 'object_id': 'a'}]}
    conn.execute('INSERT INTO matching_network_snapshot_v2 VALUES (1,?,?)', (digest(payload), json.dumps(payload)))
    assert matching_snapshot(conn, network)['bindings'] == payload['bindings']
    network['profiles']['a']['identity'] = {'name': 'new'}
    assert matching_snapshot(conn, network) is None
    conn.close()


def test_read_connection_denies_writes(tmp_path, monkeypatch):
    path = tmp_path / 'db.sqlite'
    conn = sqlite3.connect(path); conn.execute('CREATE TABLE sample(id INTEGER)'); conn.close()
    monkeypatch.setattr('app.api.workbench.get_v2_db_path', lambda: path)
    with read_connection() as conn:
        with pytest.raises(sqlite3.OperationalError):
            conn.execute('INSERT INTO sample VALUES (1)')
        assert conn.execute('SELECT COUNT(*) FROM sample').fetchone()[0] == 0


def test_chain_keeps_multiple_parents_and_distinct_same_name_nodes():
    rows = [dict(node_id='a', name='same', layer=0, children=['c']),
            dict(node_id='b', name='same', layer=0, children=['c']),
            dict(node_id='c', name='child', layer=1, parent=['a','b'], children=['missing'])]
    bindings = [dict(node_id=n, object_id='shared') for n in ('a','b')]
    first = project_chain('domain1', rows, 'v1', bindings)
    second = project_chain('domain2', rows, 'v1', bindings)
    assert len(first['nodes']) == 3 and len(first['edges']) == 2
    assert first['nodes'][0]['id'] != first['nodes'][1]['id']
    assert first['nodes'][0]['id'] != second['nodes'][0]['id']
    assert first['nodes'][0]['object_id'] == first['nodes'][1]['object_id'] == 'shared'
    assert first['nodes'][2]['object_id'] is None
    assert first['missing_edge_count'] == 1


def test_chain_stale_config_never_uses_current_structure(monkeypatch):
    monkeypatch.setattr('app.api.workbench.domain_context', lambda _: ([{'node_id':'new'}], 'new'))
    result = chain_views([dict(domain_id='d', node_id='old', object_id='o', config_hash='old')])
    assert result[0]['status'] == 'unavailable'
    assert result[0]['nodes'] == []


def test_structure_node_does_not_inherit_object_binding():
    row = dict(node_id='root', name='group', layer=0, children=[], raw_node={
        'object_identity':dict(role='structural_group', proposal=None, unresolved_reason='group')})
    result = project_chain('d', [row], 'v1', [])
    assert result['nodes'][0]['kind'] == 'structure'
    assert result['nodes'][0]['object_id'] is None


def test_duplicate_node_id_rejected():
    with pytest.raises(ValueError, match='duplicate_research_node_id'):
        project_chain('d', [dict(node_id='a'),dict(node_id='a')], 'v', [])
