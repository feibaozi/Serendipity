from fastapi.testclient import TestClient

from app.main import app
from app.scoring.explainable import compute_stock_fact_score


def _profile():
    return {
        "profile_at": "2026-08-21T16:00:00+00:00",
        "daily_summary": {"return_20d": 12, "return_60d": 24},
        "financial_summary": {
            "roe": 16,
            "or_yoy": 30,
            "netprofit_yoy": 25,
            "grossprofit_margin": 40,
            "debt_to_assets": 40,
        },
        "source_summary": [{"label": "financial", "ok": True, "source_id": "test/financial"}],
    }


def _facts():
    return {
        "trade_date": "2026-08-21",
        "status": "passed",
        "facts": {
            "stock_daily": {"key": "stock_daily", "status": "passed", "row_count": 1, "source_ids": ["test/daily"], "rows": [{"close": 10}]},
            "capital_flow": {
                "key": "capital_flow", "label": "个股资金流", "status": "passed", "row_count": 1,
                "source_ids": ["test/moneyflow"], "rows": [{"net_mf_amount": 40, "buy_sm_amount": 10, "buy_md_amount": 10, "buy_lg_amount": 10, "buy_elg_amount": 10}],
            },
            "valuation": {
                "key": "valuation", "label": "每日估值与流动性", "status": "passed", "row_count": 1,
                "source_ids": ["test/valuation"], "rows": [{"pe_ttm": 12, "pb": 1.5, "turnover_rate": 3}],
            },
            "adjustment_factor": {"key": "adjustment_factor", "status": "passed", "row_count": 1, "source_ids": ["test/adj"], "rows": [{"adj_factor": 1}]},
            "corporate_actions": {"key": "corporate_actions", "status": "not_applicable", "row_count": 0, "source_ids": [], "rows": []},
            "overseas_commodity": {"key": "overseas_commodity", "status": "passed", "row_count": 1, "source_ids": ["test/overseas"], "rows": []},
            "macro_series": {"key": "macro_series", "status": "passed", "row_count": 1, "source_ids": ["test/macro"], "rows": []},
        },
    }


def test_fact_score_uses_historical_fields_and_exposes_unscored_context():
    result = compute_stock_fact_score(_profile(), _facts())

    assert result["score_version"] == "stock_fact_rule_v2"
    assert result["quality_status"] == "passed"
    assert [factor["factor_id"] for factor in result["factors"]] == [
        "trend_momentum",
        "capital_flow_balance",
        "valuation",
        "liquidity",
        "financial_quality",
        "risk_control",
        "fact_quality",
    ]
    assert result["factors"][1]["score"] == 100
    assert result["factors"][2]["score"] == 75
    assert result["unscored_context"]["corporate_actions"]["status"] == "not_applicable"
    assert result["source_quality"]["fact_trade_date"] == "2026-08-21"
    assert result["source_quality"]["fact_coverage"]["status"] == "passed"
    assert result["source_quality"]["fact_coverage"]["complete_stock_count"] == 1
    assert len(result["source_quality"]["fact_coverage"]["layers"]) == 4


def test_fact_score_is_partial_when_a_required_fact_is_missing():
    facts = _facts()
    facts["status"] = "partial"
    facts["facts"]["capital_flow"] = {"key": "capital_flow", "status": "missing", "row_count": 0, "source_ids": [], "rows": []}

    result = compute_stock_fact_score(_profile(), facts)

    assert result["quality_status"] == "partial"
    assert "capital_flow_balance" in result["missing_items"]
    capital_factor = next(item for item in result["factors"] if item["factor_id"] == "capital_flow_balance")
    assert capital_factor["score"] == 50
    assert result["source_quality"]["fact_coverage"]["status"] == "partial"
    assert result["source_quality"]["fact_coverage"]["complete_stock_count"] == 0


def test_unscored_public_context_does_not_degrade_complete_stock_factors():
    facts = _facts()
    facts["status"] = "partial"
    facts["facts"]["macro_series"]["status"] = "missing"
    facts["facts"]["overseas_commodity"]["status"] = "missing"
    facts["facts"]["market_breadth"] = {"key": "market_breadth", "status": "partial", "rows": []}
    result = compute_stock_fact_score(_profile(), facts)
    assert result["quality_status"] == "passed"
    assert result["unscored_context"]["international"]["macro_series"]["status"] == "missing"
    assert result["source_quality"]["fact_coverage"]["status"] == "passed"


def test_fact_score_v2_keeps_financial_gaps_visible():
    profile = _profile()
    profile["financial_summary"] = {"roe": 12}

    result = compute_stock_fact_score(profile, _facts())

    assert result["score_version"] == "stock_fact_rule_v2"
    assert result["quality_status"] == "partial"
    assert "financial_quality" in result["missing_items"]
    assert "risk_control" in result["missing_items"]
    assert result["factors"][4]["score"] == 56.6667
    assert result["factors"][5]["score"] == 50


def test_fact_score_api_endpoint(monkeypatch):
    from app.api import scores as api_scores

    captured = {}

    def fake_evaluation(symbol, **kwargs):
        captured.update(kwargs)
        return {"ok": True, "data": {"fact_score": {"score_version": "stock_fact_rule_v2", "total_score": 68},
                                      "fact_evidence": _facts()}, "error": None}

    monkeypatch.setattr(api_scores, "evaluate_stock", fake_evaluation)
    response = TestClient(app).get("/api/v2/scores/stocks/000001/fact-score", params={
        "as_of": "2026-08-21T23:59:59+08:00", "universe_snapshot_id": "uv-test",
    })

    assert response.status_code == 200
    assert response.json()["ok"] is True
    assert response.json()["data"]["score"]["score_version"] == "stock_fact_rule_v2"
    assert response.json()["data"]["fact_evidence"]["trade_date"] == "2026-08-21"
    assert captured["as_of"] == "2026-08-21T23:59:59+08:00"
    assert captured["universe_snapshot_id"] == "uv-test"
