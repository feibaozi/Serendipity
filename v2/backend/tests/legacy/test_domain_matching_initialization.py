import sqlite3

import pytest

from app.domains import initialization
from app.object_graph import workflow


@pytest.fixture
def readonly_db(tmp_path, monkeypatch):
    path = tmp_path / 'readonly.db'
    conn = sqlite3.connect(path)
    conn.execute('CREATE TABLE domain_node_binding_v2 (domain_id, object_id, ended_at)')
    conn.execute("INSERT INTO domain_node_binding_v2 VALUES ('demo', 'object-demo', NULL)")
    conn.commit()
    conn.close()

    def connect():
        conn = sqlite3.connect(path.as_uri() + '?mode=ro', uri=True)
        conn.row_factory = sqlite3.Row
        return conn

    monkeypatch.setattr(workflow, 'get_conn', connect)
    monkeypatch.setattr(workflow, 'domain_context', lambda domain: ([], 'fixture-config'))
    monkeypatch.setattr(workflow, 'get_domain_binding_status', lambda domain: {
        'status': 'ready', 'nodes': [{'node_id': 'node-demo', 'status': 'bound'}]})
    monkeypatch.setattr(workflow, 'validate_indexes', lambda conn, snapshot: None)
    monkeypatch.setattr(workflow, 'load_required_driver_ids', lambda conn: [])
    return path


def test_unpublished_matching_network_is_not_ready_and_does_not_initialize(readonly_db):
    result = initialization._matching_network_status('demo')
    assert result == {'status': 'blocked', 'network_id': None,
                      'error_code': 'matching_network_not_published', 'llm_calls': 0}
    with sqlite3.connect(readonly_db) as conn:
        assert conn.execute('SELECT count(*) FROM sqlite_master WHERE type=\'table\'').fetchone()[0] == 1


@pytest.mark.parametrize('error', ['network_profile_stale: object-demo',
                                  'network_binding_stale: demo', 'matching_network_scope_changed'])
def test_published_network_must_pass_current_validation(readonly_db, monkeypatch, error):
    snapshot = {'network_id': 'published', 'profiles': {'object-demo': {}}}
    monkeypatch.setattr(workflow, 'read_network', lambda conn: snapshot)

    def validate(conn, value):
        assert value is snapshot
        raise ValueError(error)

    monkeypatch.setattr(workflow, 'validate_current', validate)
    assert initialization._matching_network_status('demo') == {
        'status': 'blocked', 'network_id': 'published', 'error_code': error, 'llm_calls': 0}


def test_matching_network_requires_domain_coverage(readonly_db, monkeypatch):
    monkeypatch.setattr(workflow, 'read_network', lambda conn: {
        'network_id': 'published', 'profiles': {}, 'bindings': []})
    monkeypatch.setattr(workflow, 'validate_current', lambda conn, snapshot: None)
    assert initialization._matching_network_status('demo')['error_code'] == 'domain_outside_network'


def test_valid_published_network_is_ready(readonly_db, monkeypatch):
    monkeypatch.setattr(workflow, 'read_network', lambda conn: {
        'network_id': 'published', 'profiles': {'object-demo': {}},
        'bindings': [{'domain_id': 'demo', 'node_id': 'node-demo'}],
        'graph': {'profiles': [{'id': 'object-demo', 'terminal': False}]}})
    monkeypatch.setattr(workflow, 'validate_current', lambda conn, snapshot: None)
    assert initialization._matching_network_status('demo') == {
        'status': 'ready', 'network_id': 'published', 'error_code': None, 'llm_calls': 0}
    assert 'matching_network' in initialization.REQUIRED_INITIALIZATION_STEP_ORDER
    assert 'graph' not in initialization.REQUIRED_INITIALIZATION_STEP_ORDER


def test_published_network_with_missing_index_is_not_ready(readonly_db, monkeypatch):
    monkeypatch.setattr(workflow, 'read_network', lambda conn: {'network_id': 'published'})
    monkeypatch.setattr(workflow, 'validate_current', lambda conn, snapshot: None)

    def missing(conn, snapshot):
        raise ValueError('network_index_not_ready: object-demo')

    monkeypatch.setattr(workflow, 'validate_indexes', missing)
    assert initialization._matching_network_status('demo')['error_code'] == 'network_index_not_ready: object-demo'


def test_identity_alone_cannot_make_matching_network_ready(readonly_db, monkeypatch):
    monkeypatch.setattr(workflow, 'get_domain_binding_status', lambda domain: {'status': 'pending'})
    monkeypatch.setattr(workflow, 'read_network', lambda conn: pytest.fail('identity is incomplete'))
    assert initialization._matching_network_status('demo')['error_code'] == 'domain_identity_not_ready'


def test_shared_driver_catalog_must_already_be_registered(readonly_db, monkeypatch):
    monkeypatch.setattr(workflow, 'read_network', lambda conn: {'network_id': 'published'})
    monkeypatch.setattr(workflow, 'validate_current', lambda conn, snapshot: None)

    def missing(conn):
        raise ValueError('driver_catalog_not_registered: fixture-driver')

    monkeypatch.setattr(workflow, 'load_required_driver_ids', missing)
    assert initialization._matching_network_status('demo')['error_code'] == 'driver_catalog_not_registered: fixture-driver'
