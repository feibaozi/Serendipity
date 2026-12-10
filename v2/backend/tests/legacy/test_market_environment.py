from pathlib import Path

from fastapi.testclient import TestClient

from app.db import connection
from app.main import app
from app.data_history.market_breadth import upsert_market_breadth_records
from app.data_history.market_environment import (
    get_latest_market_environment_snapshot,
    persist_market_environment_score,
)
from app.scoring.market_environment import compute_market_environment_score


def _use_temp_db(monkeypatch, tmp_path: Path) -> None:
    monkeypatch.setattr(connection, "get_v2_db_path", lambda: tmp_path / "market_environment.db")


def _breadth_rows(count: int = 8) -> list[dict]:
    rows = []
    for index in range(count):
        rows.append(
            {
                "trade_date": f"2026-08-{index + 1:02d}",
                "up_count": 2800 + index * 20,
                "down_count": 1800 - index * 10,
                "limit_up_count": 55 + index,
                "limit_down_count": 8,
                "broken_board_count": None,
                "total_stock_count": 5000,
                "amount": 500_000_000_000 + index * 10_000_000_000,
            }
        )
    return rows


def test_market_environment_score_is_explainable_and_marks_missing_index_data():
    result = compute_market_environment_score(_breadth_rows())

    assert result["score_type"] == "market_regime"
    assert result["score_version"] == "market_regime_rule_score_v1"
    assert 0 <= result["total_score"] <= 100
    assert result["regime_label"] in {"主升环境", "可交易环境", "震荡环境", "弱势环境", "退潮环境"}
    assert result["quality_status"] == "partial"
    assert "index_trend" in result["missing_items"]
    assert len(result["factors"]) == 5
    assert round(sum(item["weight"] for item in result["factors"]), 6) == 1


def test_market_environment_snapshot_is_idempotent(monkeypatch, tmp_path):
    _use_temp_db(monkeypatch, tmp_path)
    upsert_market_breadth_records(
        _breadth_rows(),
        source_id="fake/market-breadth",
        quality_status="passed",
    )
    score = compute_market_environment_score(
        [
            {**row, "source_id": "fake/market-breadth", "quality_status": "passed"}
            for row in _breadth_rows()
        ]
    )

    first = persist_market_environment_score(score)
    second = persist_market_environment_score(score)
    latest = get_latest_market_environment_snapshot()

    assert first["snapshot_id"] == second["snapshot_id"]
    assert latest is not None
    assert latest["trade_date"] == "2026-08-08"


def test_market_environment_api_returns_latest_and_history(monkeypatch, tmp_path):
    _use_temp_db(monkeypatch, tmp_path)
    upsert_market_breadth_records(
        _breadth_rows(),
        source_id="fake/market-breadth",
        quality_status="passed",
    )
    score = compute_market_environment_score(
        [
            {**row, "source_id": "fake/market-breadth", "quality_status": "passed"}
            for row in _breadth_rows()
        ]
    )
    persist_market_environment_score(score)

    response = TestClient(app).get("/api/v2/scores/market-environment?limit=10")

    assert response.status_code == 200
    payload = response.json()
    assert payload["ok"] is True
    assert payload["data"]["latest"]["regime_label"]
    assert len(payload["data"]["history"]) == 1
