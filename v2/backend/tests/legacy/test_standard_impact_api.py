from datetime import datetime, timedelta, timezone
import json

from fastapi import FastAPI
from fastapi.testclient import TestClient
import pytest

from test_standard_readings import world, run_key, ensure, reply
from test_standard_relations import bind_fixture, module
from app.api import object_graph as api
from app.db import connection
from app.domains import catalog


@pytest.fixture
def client(monkeypatch, tmp_path):
    domains, chains = tmp_path / 'domains', tmp_path / 'chains'
    domains.mkdir()
    chains.mkdir()
    monkeypatch.setattr(catalog, '_domains_dir', lambda: domains)
    monkeypatch.setattr(catalog, '_chains_dir', lambda: chains)
    for domain in ('first', 'second', 'stale', 'unbound'):
        (domains / f'{domain}.yaml').write_text(f'domain:\n  id: {domain}\n', encoding='utf-8')
        (chains / f'{domain}.json').write_text(json.dumps({
            'chain_id': domain, 'layers': [{'layer': 0, 'nodes': [{'id': 'same', 'name': 'Shared product'}]}]
        }), encoding='utf-8')
    app = FastAPI()
    app.include_router(api.router)
    return TestClient(app)


def test_two_domains_return_full_frozen_impacts_without_writes(run_key, client, tmp_path):
    reading = ensure(run_key, executor=reply)
    conn = connection.get_conn()
    try:
        module().admit_reading(conn, reading['reading_id'])
        for domain in ('first', 'second', 'stale'):
            bind_fixture(conn, domain, 'same')
            if domain != 'stale':
                conn.execute('UPDATE domain_node_binding_v2 SET config_hash=? WHERE domain_id=?',
                             (api.node_context(domain, 'same')[1], domain))
                conn.commit()
        before = '\n'.join(conn.iterdump())
        as_of = (datetime.now(timezone.utc) + timedelta(seconds=1)).isoformat()
        def read(domain, **params):
            return client.get('/object-graph/node-impacts', params={
                'domain_id': domain, 'node_id': 'same', 'as_of': as_of, **params})
        first, second = read('first'), read('second')
        assert first.status_code == second.status_code == 200
        assert first.json()['object_view'] == second.json()['object_view']
        assert len(first.json()['object_view']['impact_ids']) == 2
        assert first.json()['object_view']['relations'][0]['answer'] == reading['answer']
        (tmp_path / 'api-response.json').write_text(json.dumps(first.json()), encoding='utf-8')
        assert read('stale').json()['status'] == 'stale'
        assert read('unbound').json()['status'] == 'unbound'
        assert read('first', node_id='missing').status_code == 404
        assert read('missing-domain').status_code == 404
        assert read('first', as_of='2026-09-02T00:00:00Z').json()['object_view']['relations'] == []
        assert read('first', as_of='2026-09-02T00:00:00').status_code == 422
        assert '\n'.join(conn.iterdump()) == before
    finally:
        conn.close()


@pytest.mark.parametrize('identity,status', [
    ({'role':'structural_group','proposal':None,'unresolved_reason':'Research organization only'},'structural_null'),
    ({'role':'structural_group','proposal':None},'unbound'),
    ({'role':'object','proposal':None,'unresolved_reason':'Missing definition'},'unbound'),
])
def test_node_detail_uses_structural_null_without_object_or_child_inheritance(run_key, client, monkeypatch, identity, status):
    node={'node_id':'group','name':'Research group','raw_node':{'object_identity':identity}}
    monkeypatch.setattr(api,'node_context',lambda *_:(node,'fixture-config'))
    conn=connection.get_conn()
    try:
        before='\n'.join(conn.iterdump())
        response=client.get('/object-graph/node-impacts',params={
            'domain_id':'first','node_id':'group','as_of':datetime.now(timezone.utc).isoformat()})
        assert response.status_code==200 and response.json()['status']==status
        assert 'object_id' not in response.json() and 'object_view' not in response.json()
        assert '\n'.join(conn.iterdump())==before
    finally:
        conn.close()
