from fastapi.testclient import TestClient

from app.backtests.industry_attribution import build_industry_attribution
from app.market_universe.sector_source_contract import CHOICE_SECTOR_SOURCE_ID
from app.main import app


def _evidence(*, strict_ready: bool = True):
    return {
        "status": "ready" if strict_ready else "blocked",
        "strict_ready": strict_ready,
        "expected_pair_count": 2,
        "observed_pair_count": 2 if strict_ready else 1,
        "missing_pair_count": 0 if strict_ready else 1,
        "ambiguous_pair_count": 0,
        "coverage_pct": 100.0 if strict_ready else 50.0,
        "source_ids": [CHOICE_SECTOR_SOURCE_ID],
        "evidence": [
            {
                "stock_code": "000001",
                "trade_date": "2026-01-02",
                "status": "verified",
                "levels": {
                    "l1": [{"sector_code": "L1", "sector_name": "一级"}],
                    "l2": [{"sector_code": "L2", "sector_name": "二级"}],
                    "l3": [{"sector_code": "L3", "sector_name": "三级"}],
                },
            },
            {
                "stock_code": "000002",
                "trade_date": "2026-01-02",
                "status": "verified",
                "levels": {
                    "l1": [{"sector_code": "L1", "sector_name": "一级"}],
                    "l2": [{"sector_code": "L2", "sector_name": "二级"}],
                    "l3": [{"sector_code": "L3", "sector_name": "三级"}],
                },
            },
        ],
    }


def test_industry_attribution_reconciles_weighted_contribution():
    result = build_industry_attribution(
        [
            {"stock_code": "000001", "actual_entry_date": "2026-01-02", "weight": 0.5, "return_pct": 10.0},
            {"stock_code": "000002", "actual_entry_date": "2026-01-02", "weight": 0.5, "return_pct": -2.0},
        ],
        _evidence(),
        level="l3",
    )

    assert result["status"] == "ready"
    assert len(result["rows"]) == 1
    row = result["rows"][0]
    assert row["position_count"] == 2
    assert row["weight_pct"] == 100.0
    assert row["industry_return_pct"] == 4.0
    assert row["contribution_pct"] == 4.0
    assert result["provenance"]["current_label_fallback"] is False
    assert result["provenance"]["source_id"] == CHOICE_SECTOR_SOURCE_ID
    assert result["provenance"]["taxonomy"] == "choice"


def test_industry_attribution_splits_weight_across_choice_multi_membership():
    evidence = _evidence()
    evidence["evidence"][0]["levels"]["l3"] = [
        {"sector_code": "L3A", "sector_name": "三级A"},
        {"sector_code": "L3B", "sector_name": "三级B"},
    ]
    result = build_industry_attribution(
        [{"stock_code": "000001", "actual_entry_date": "2026-01-02", "weight": 1.0, "return_pct": 10.0}],
        evidence,
        level="l3",
    )

    assert result["status"] == "ready"
    assert {row["sector_code"] for row in result["rows"]} == {"L3A", "L3B"}
    assert sum(row["weight"] for row in result["rows"]) == 1.0
    assert sum(row["contribution_pct"] for row in result["rows"]) == 10.0


def test_industry_attribution_blocks_without_strict_evidence():
    result = build_industry_attribution(
        [{"stock_code": "000001", "actual_entry_date": "2026-01-02", "weight": 1.0, "return_pct": 10.0}],
        _evidence(strict_ready=False),
    )

    assert result["status"] == "blocked"
    assert result["rows"] == []
    assert result["quality_gate"]["missing_pair_count"] == 1


def test_industry_attribution_api_exposes_level(monkeypatch):
    monkeypatch.setattr(
        "app.api.backtests.get_static_backtest_industry_attribution",
        lambda run_id, *, level: {"run_id": run_id, "level": level, "status": "blocked", "strict_ready": False, "rows": []},
    )

    response = TestClient(app).get("/api/v2/backtests/static/demo/industry-attribution?level=l2")
    assert response.status_code == 200
    assert response.json()["data"]["run_id"] == "demo"
    assert response.json()["data"]["level"] == "l2"
