from dataclasses import replace

from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.api import scores
from app.scoring.context import StockEvaluationContext


def test_retired_routes_and_unscoped_evidence_are_unavailable():
    app = FastAPI()
    app.include_router(scores.router, prefix="/api/v2")
    with TestClient(app) as client:
        assert client.get('/api/v2/scores/stocks/000001').status_code == 404
        assert client.get('/api/v2/scores/stocks/000001/alpha').status_code == 404
        assert client.get('/api/v2/scores/stocks/000001/evidence').status_code == 422
        assert client.post('/api/v2/scores/stocks/000001/evidence').status_code == 422


def test_evidence_save_rejects_changed_configuration_before_writing(monkeypatch):
    context = StockEvaluationContext('000001', 'research_fit', 'stock_alpha_rule_v1',
        '2026-09-10T16:00:00+08:00', '2026-09-10', 'uv-test', 'solar', 'node', 'old')
    monkeypatch.setattr(scores, 'evaluate_stock', lambda *args, **kwargs: {'ok': True, 'data': {
        'profile': {'symbol': '000001'}, 'research_fit': {'total_score': 70,
            'evaluation_context': replace(context, config_hash='new').to_dict()}}})
    monkeypatch.setattr(scores, 'persist_stock_score_evidence', lambda *args, **kwargs: (_ for _ in ()).throw(AssertionError('must not write')))
    result = scores.persist_stock_score_evidence_endpoint('000001', scores.StockEvidenceRequest(context=context))
    assert result.ok is False and 'context changed' in result.error


def test_context_score_delegates_single_evaluation(monkeypatch):
    calls = []
    def evaluate(symbol, **kwargs):
        calls.append(kwargs)
        return {'ok': True, 'data': {'research_fit': {'total_score': 70}}}
    monkeypatch.setattr(scores, 'evaluate_stock', evaluate)
    result = scores.stock_context_score('000001', as_of='2026-09-10T16:00:00+08:00',
        universe_snapshot_id='uv-test', domain_id='solar', chain_node_id='node')
    assert result.data['score']['total_score'] == 70
    assert len(calls) == 1 and calls[0]['chain_node_id'] == 'node'
