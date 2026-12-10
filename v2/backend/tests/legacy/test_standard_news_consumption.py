from datetime import datetime, timezone, timedelta
import json

from fastapi import FastAPI
from fastapi.testclient import TestClient
import pytest

from app.api.object_graph import router
from app.news_policy.projections import target_impacts, shared_impacts, brief_impacts
from app.object_graph.models import ObjectDraft
from app.object_graph.repository import create_object
from test_matching_network import world, subject, Encoder
from test_standard_news_daily import configured, run
from test_market_driver_consumption import setup as driver_setup, payload as driver_payload


def test_domain_and_theme_project_full_results_without_writes(configured, tmp_path, world):
    conn, snapshot = configured
    run(configured, tmp_path)
    cutoff = datetime.now(timezone.utc)
    before = '\n'.join(conn.iterdump())
    alpha = target_impacts(conn, target_type='domain', target_id='alpha', as_of=cutoff)
    beta = target_impacts(conn, target_type='theme', target_id='memory', domain_id='beta', as_of=cutoff)
    assert alpha['objects'] == beta['objects']
    assert len(alpha['objects'][0]['items'][0]['groups']) == 2
    assert alpha['navigation_contract'] == 'article_navigation_v1'
    summary = brief_impacts(conn, as_of=cutoff)
    assert summary['object_count'] == 1  # two bindings, one real identity
    assert 'evaluation' not in summary
    assert summary['objects'] == alpha['objects']
    assert summary['shared']['impacts'] == []
    assert '\n'.join(conn.iterdump()) == before
    historical = target_impacts(conn, target_type='domain', target_id='alpha',
                                as_of=cutoff - timedelta(days=1))
    assert historical['objects'] == []
    root, _ = world
    path = root / 'config/domains/alpha.yaml'
    path.write_text(path.read_text() + '\n# changed', encoding='utf-8')
    stale = target_impacts(conn, target_type='domain', target_id='alpha', as_of=cutoff)
    assert stale['status'] == 'partial' and stale['objects'] == []
    assert stale['unresolved'][0]['status'] == 'stale'


def test_stock_identity_is_exact_not_an_industry_proxy(configured):
    conn, _ = configured
    cutoff = datetime.now(timezone.utc)
    assert target_impacts(conn, target_type='stock', target_id='600000.SH', as_of=cutoff)['objects'] == []
    assert target_impacts(conn, target_type='stock', target_id='600000', as_of=cutoff)['unresolved'][0]['status'] == 'security_identity_unavailable'
    with pytest.raises(ValueError, match='exchange_qualified'):
        target_impacts(conn, target_type='stock', target_id='arbitrary', as_of=cutoff)
    draft = ObjectDraft(kind='organization', name='Issuer', definition='Listed issuer',
                        identity={'registry': 'SSE', 'registry_id': '600000', 'jurisdiction': 'CN'},
                        evidence=[{'source_kind': 'registry', 'source_ref': 'fixture/issuer',
                                   'statement': 'Explicit exchange registration'}])
    obj = create_object(draft)['object']
    found = target_impacts(conn, target_type='stock', target_id='600000.SH', as_of=datetime.now(timezone.utc))
    assert found['objects'][0]['object_id'] == obj['object_id']
    assert found['objects'][0]['items'] == []
    assert not target_impacts(conn, target_type='stock', target_id='600000.SZ',
                              as_of=datetime.now(timezone.utc))['objects']
    from app.data_history.stock_basic import upsert_stock_basic_records
    upsert_stock_basic_records([{'stock_code': '600000', 'stock_name': 'Issuer',
                                'ts_code': '600000.SH'}], source_id='fixture')
    assert target_impacts(conn, target_type='stock', target_id='600000',
                          as_of=datetime.now(timezone.utc))['objects'][0]['object_id'] == obj['object_id']
    create_object(ObjectDraft(kind='financial_asset', name='Issuer stock', definition='Listed shares',
        identity={'market': 'SSE', 'instrument_type': 'stock', 'instrument_code': '600000', 'currency': 'CNY'},
        evidence=draft.evidence))
    with pytest.raises(ValueError, match='ambiguous_stock_standard_identity'):
        target_impacts(conn, target_type='stock', target_id='600000.SH', as_of=datetime.now(timezone.utc))


def test_consumption_api_is_read_only_and_rejects_invalid_scope(configured, tmp_path):
    conn, _ = configured
    run(configured, tmp_path)
    app = FastAPI()
    app.include_router(router, prefix='/api/v2')
    before = '\n'.join(conn.iterdump())
    with TestClient(app) as client:
        args = {'as_of': datetime.now(timezone.utc).isoformat(), 'target_type': 'domain', 'target_id': 'alpha'}
        result = client.get('/api/v2/object-graph/target-impacts', params=args)
        assert result.status_code == 200 and result.json()['relation_count'] == 1
        (tmp_path / 'target-api.json').write_text(json.dumps(result.json()), encoding='utf-8')
        assert client.get('/api/v2/object-graph/target-impacts', params={**args, 'as_of': '2026-10-23'}).status_code == 422
        assert client.get('/api/v2/object-graph/target-impacts', params={**args, 'target_id': 'missing'}).status_code == 404
        assert client.get('/api/v2/object-graph/target-impacts', params={**args,
            'target_type': 'theme', 'target_id': 'memory'}).status_code == 422
        assert client.get('/api/v2/object-graph/target-impacts', params={**args,
            'target_type': 'theme', 'target_id': 'missing', 'domain_id': 'alpha'}).status_code == 404
        assert client.get('/api/v2/object-graph/shared-impacts', params={'as_of': args['as_of']}).json()['impacts'] == []
        assert client.get('/api/v2/object-graph/shared-impacts', params={'as_of': args['as_of'], 'market': 'bogus'}).status_code == 422
    assert '\n'.join(conn.iterdump()) == before


def test_shared_api_keeps_market_conditions_time_and_original_citations(driver_setup, tmp_path):
    from app.db import connection
    from app.news_policy.driver_repository import claim, finish
    conn = connection.get_conn()
    try:
        owner = claim(conn, driver_setup)
        finish(conn, driver_setup, owner, raw=json.dumps(driver_payload()), model='fixture')
        before = '\n'.join(conn.iterdump())
        app = FastAPI()
        app.include_router(router, prefix='/api/v2')
        with TestClient(app) as client:
            args = {'as_of': datetime.now(timezone.utc).isoformat()}
            result = client.get('/api/v2/object-graph/shared-impacts', params=args).json()
            (tmp_path / 'shared-api.json').write_text(json.dumps(result), encoding='utf-8')
            assert result['impacts'][0]['conditions'] == ['If implemented']
            assert result['impacts'][0]['citations'] == {'s1': 'A policy statement.'}
            assert result['numeric_evaluation'] == 'not_applicable'
            assert not client.get('/api/v2/object-graph/shared-impacts', params={
                **args, 'market': 'US_EQUITY'}).json()['impacts']
            assert not client.get('/api/v2/object-graph/shared-impacts', params={
                'as_of': '2026-09-08T23:59:59+08:00'}).json()['impacts']
        assert '\n'.join(conn.iterdump()) == before
    finally:
        conn.close()


def test_real_brief_reads_same_full_object_results(configured, tmp_path):
    from app.research.daily_brief import build_daily_research_brief
    run(configured, tmp_path)
    conn, _ = configured
    before = '\n'.join(conn.iterdump())
    brief = build_daily_research_brief(trade_date=datetime.now().date().isoformat(), domain_id='alpha')
    summary = brief['data']['domain']['text_impact']
    (tmp_path / 'brief-api.json').write_text(json.dumps(brief['data']), encoding='utf-8')
    assert summary['object_count'] == 1
    assert len(summary['objects'][0]['items'][0]['groups']) == 2
    assert summary['policy']['llm_calls'] == 0
    assert summary['shared']['impacts'] == []
    assert 'text_evidence_score_snapshot_v1' not in brief['data']['source_tables']
    assert '\n'.join(conn.iterdump()) == before


@pytest.mark.parametrize('identity,expected', [
    ({'role':'structural_group','proposal':None,'unresolved_reason':'Research grouping only'},'ready'),
    ({'role':'structural_group','proposal':None},'partial'),
    ({'role':'object','proposal':None,'unresolved_reason':'Business definition incomplete'},'partial'),
])
def test_domain_projection_uses_existing_structural_null_contract(configured, monkeypatch, identity, expected):
    from app.news_policy import projections
    conn, _ = configured
    nodes, fingerprint = projections.domain_context('alpha')
    group = {'node_id':'group','name':'Research group','raw_node':{'object_identity':identity}}
    monkeypatch.setattr(projections,'domain_context',lambda _:([*nodes,group],fingerprint))
    before = '\n'.join(conn.iterdump())
    result = projections.target_impacts(conn,target_type='domain',target_id='alpha',as_of=datetime.now(timezone.utc))
    assert result['status']==expected
    assert result['object_count']==1
    assert result['bindings'][-1]['status']==('structural_null' if expected=='ready' else 'unbound')
    assert bool(result['unresolved'])==(expected=='partial')
    assert '\n'.join(conn.iterdump())==before


def test_structural_node_projection_does_not_inherit_children(configured, monkeypatch):
    from app.news_policy import projections
    conn, _ = configured
    _, fingerprint = projections.domain_context('alpha')
    group = {'node_id':'group','name':'Research group','raw_node':{'object_identity':{
        'role':'structural_group','proposal':None,'unresolved_reason':'Research grouping only'}}}
    monkeypatch.setattr(projections,'node_context',lambda *_:(group,fingerprint))
    before = '\n'.join(conn.iterdump())
    result = projections.target_impacts(conn,target_type='chain_node',target_id='group',domain_id='alpha',
                                         as_of=datetime.now(timezone.utc))
    assert result['status']=='ready' and result['objects']==[] and not result['unresolved']
    assert result['bindings']==[{'domain_id':'alpha','node_id':'group','status':'structural_null'}]
    assert '\n'.join(conn.iterdump())==before


def test_structural_marker_does_not_hide_stale_binding(configured, monkeypatch):
    from app.news_policy import projections
    conn, _ = configured
    nodes, _ = projections.domain_context('alpha')
    nodes[0]['raw_node']['object_identity']={
        'role':'structural_group','proposal':None,'unresolved_reason':'Research grouping only'}
    monkeypatch.setattr(projections,'domain_context',lambda _:(nodes,'changed-configuration'))
    result=projections.target_impacts(conn,target_type='domain',target_id='alpha',as_of=datetime.now(timezone.utc))
    assert result['status']=='partial' and result['unresolved'][0]['status']=='stale'
