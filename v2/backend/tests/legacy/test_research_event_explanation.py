from fastapi.testclient import TestClient

from app.main import app
from app.research import service


def _detail():
    return {
        'ok': True,
        'data': {
            'event': {
                'research_event_id': 're_explanation',
                'event_type': 'historical_signal_confirmed',
                'event_time': '2026-08-14T09:30:00+08:00',
                'domain_id': 'minor_metals_all',
                'theme_id': 'ammonium_paratungstate',
                'status': 'active',
                'scope_status': 'resolved',
                'universe_snapshot_id': 'uv2-test',
                'metadata': {
                    'theme_name': '仲钨酸铵',
                    'returns_deferred': False,
                    'lifecycle': {
                        'first_signal_date': '2026-08-12',
                        'last_signal_date': '2026-08-14',
                        'active_days': 3,
                        'current_action_label': 'candidate',
                        'peak_action_label': 'track',
                    },
                    'score_range': {'theme_score_min': 54.2, 'theme_score_max': 68.1},
                    'timeline': [
                        {'trade_date': '2026-08-12', 'theme_score': 54.2, 'stage_label': '观察', 'chain_score': 60.0, 'action_label': 'candidate', 'quality_status': 'verified'},
                        {
                            'trade_date': '2026-08-14',
                            'theme_score': 68.1,
                            'industrial_logic_score': 72.4,
                            'market_confirmation_score': 64.5,
                            'stage_label': '发酵',
                            'chain_score': 72.0,
                            'action_label': 'track',
                            'quality_status': 'verified',
                            'version_contract': {
                                'theme_score_version': 'theme_mainline_dynamic_v2',
                                'theme_stage_version': 'theme_stage_rule_v1',
                                'trade_signal_version': 'trade_signal_rule_v1',
                            },
                        },
                    ],
                    'evidence': {
                        'source_ids': ['theme_series.points', 'historical_scoring_linkage_replay_v1'],
                        'quality_statuses': ['verified'],
                        'future_data_used': False,
                    },
                },
            },
            'basket': [
                {'stock_code': '000657', 'stock_name': '中钨高新', 'weight': 1.0, 'selection_reason': {'method': 'historical_signal_preview'}},
            ],
            'returns': [
                {'horizon_days': 5, 'status': 'settled', 'basket_return_pct': 8.0, 'benchmark_return_pct': 4.0, 'excess_return_pct': 4.0, 'max_drawdown_pct': -3.0, 'detail': {'attribution': {'top_contributors': [{'stock_code': '000657', 'contribution_pct': 100.0}]}}},
                {'horizon_days': 20, 'status': 'settled', 'basket_return_pct': 12.0, 'benchmark_return_pct': 6.0, 'excess_return_pct': 6.0, 'max_drawdown_pct': -4.0, 'detail': {'attribution': {'top_contributors': [{'stock_code': '000657', 'contribution_pct': 100.0}]}}},
            ],
        },
        'error': None,
    }


def test_build_research_event_explanation_uses_persisted_evidence(monkeypatch):
    monkeypatch.setattr(service, 'get_research_event', lambda research_event_id, **_: _detail())

    result = service.build_research_event_explanation('re_explanation')

    assert result['ok'] is True
    data = result['data']
    assert data['version'] == 'research_event_explanation_v1'
    assert data['conclusion']['code'] == 'trend_continuation'
    assert data['conclusion']['quality_status'] == 'passed'
    assert data['conclusion']['confidence'] == 'medium'
    assert data['thesis']['first_signal_date'] == '2026-08-12'
    assert len(data['score_timeline']) == 2
    assert data['evidence_chain'][0]['value'] == 68.1
    assert data['return_validation']['settled_horizons'] == [5, 20]
    assert any(flag['code'] == 'single_stock_concentration' for flag in data['risk_flags'])
    assert data['future_data_used'] is False
    assert data['decision_chain']['status'] == 'complete'
    assert data['decision_chain']['event_date'] == '2026-08-14'
    assert data['decision_chain']['nodes'][0]['score'] == 72.4
    assert data['decision_chain']['nodes'][2]['value'] == '发酵'
    assert data['decision_chain']['nodes'][3]['value'] == 'track'


def test_decision_chain_marks_missing_components_without_current_data(monkeypatch):
    detail = _detail()
    detail['data']['event']['scope_status'] = 'scope_missing'
    detail['data']['event']['universe_snapshot_id'] = None
    detail['data']['event']['metadata']['timeline'][1].pop('industrial_logic_score')
    detail['data']['event']['metadata']['timeline'][1].pop('market_confirmation_score')
    monkeypatch.setattr(service, 'get_research_event', lambda research_event_id, **_: detail)

    result = service.build_research_event_explanation('re_explanation')

    chain = result['data']['decision_chain']
    assert chain['status'] == 'partial'
    assert chain['future_data_used'] is False
    assert chain['missing_nodes'] == ['industrial_logic', 'market_confirmation']
    assert chain['nodes'][0]['source'] is None
    assert chain['nodes'][2]['value'] == '发酵'


def test_build_research_event_explanation_preserves_insufficient_data(monkeypatch):
    detail = _detail()
    detail['data']['event']['metadata']['returns_deferred'] = True
    detail['data']['returns'] = []
    monkeypatch.setattr(service, 'get_research_event', lambda research_event_id, **_: detail)

    result = service.build_research_event_explanation('re_explanation')

    assert result['data']['conclusion']['code'] == 'returns_pending'
    assert result['data']['conclusion']['quality_status'] == 'insufficient_data'
    assert result['data']['return_validation']['settlement_status'] == 'pending'
    assert any(flag['code'] == 'returns_pending' for flag in result['data']['risk_flags'])


def test_research_event_explanation_api(monkeypatch):
    from app.api import research as api_research

    monkeypatch.setattr(api_research, 'build_research_event_explanation', lambda research_event_id: {
        'ok': True,
        'data': {'research_event_id': research_event_id, 'version': 'research_event_explanation_v1'},
        'error': None,
    })

    response = TestClient(app).get('/api/v2/research/events/re_explanation/explanation')

    assert response.status_code == 200
    assert response.json()['data']['version'] == 'research_event_explanation_v1'
