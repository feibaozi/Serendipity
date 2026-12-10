from datetime import date, timedelta

from fastapi.testclient import TestClient

from app.db import connection
from app.main import app
from app.backtests.benchmark import upsert_benchmark_daily_records
from app.data_history.stock_daily import upsert_stock_daily_records
from app.signals.action_review import review_trade_signal_history
from app.signals.trade_execution import persist_trade_signal_snapshot


def _seed_signal_and_daily(monkeypatch, tmp_path, *, row_count=21):
    monkeypatch.setattr(connection, "get_v2_db_path", lambda: tmp_path / "review.db")
    persist_trade_signal_snapshot(
        "000001",
        {
            "score_version": "trade_signal_rule_v1",
            "score_schema_version": "score_v2_protocol_v1",
            "as_of": "2026-08-01T15:00:00+08:00",
            "total_score": 82,
            "action_label": "candidate",
            "context": {"domain_id": "demo", "theme_id": "theme-a"},
        },
        stock_name="测试股票",
        domain_id="demo",
        theme_id="theme-a",
    )
    start = date(2026, 8, 2)
    rows = []
    for index in range(row_count):
        current = start + timedelta(days=index)
        close = 10 + index * 0.1
        rows.append(
            {
                "trade_date": current.isoformat(),
                "stock_code": "000001",
                "open": 10,
                "close": close,
                "high": close,
                "low": 10,
                "amount": 1_000_000,
            }
        )
    upsert_stock_daily_records(rows, source_id="test/daily", quality_status="passed")
    upsert_benchmark_daily_records(
        [
            {
                "trade_date": (start + timedelta(days=index)).isoformat(),
                "benchmark_code": "000300.SH",
                "open": 100,
                "close": 100 + index * 0.02,
            }
            for index in range(row_count)
        ],
        benchmark_code="000300.SH",
        source_id="test/benchmark",
        quality_status="passed",
    )


def test_trade_signal_review_calculates_horizons_and_is_idempotent(monkeypatch, tmp_path):
    _seed_signal_and_daily(monkeypatch, tmp_path)

    first = review_trade_signal_history("000001", domain_id="demo", theme_id="theme-a")
    second = review_trade_signal_history("000001", domain_id="demo", theme_id="theme-a")

    assert first["review_version"] == "trade_signal_review_rule_v1"
    assert first["coverage_status"] == "passed"
    assert first["settled_count"] == 3
    assert [row["horizon_days"] for row in first["snapshots"][0]["horizons"]] == [5, 10, 20]
    assert first["snapshots"][0]["horizons"][0]["forward_return_pct"] == 5.0
    assert first["snapshots"][0]["horizons"][0]["benchmark_status"] == "passed"
    assert first["snapshots"][0]["horizons"][0]["excess_return_pct"] == 4.9
    assert first["by_action"][0]["horizons"]["5"]["benchmark_win_rate_pct"] == 100.0
    assert second["review_count"] == first["review_count"] == 3


def test_trade_signal_review_keeps_unsettled_horizons_partial(monkeypatch, tmp_path):
    _seed_signal_and_daily(monkeypatch, tmp_path, row_count=3)

    result = review_trade_signal_history("000001", domain_id="demo", theme_id="theme-a")

    assert result["coverage_status"] == "partial"
    assert all(row["status"] == "ongoing" for row in result["snapshots"][0]["horizons"])
    assert all(row["forward_return_pct"] is None for row in result["snapshots"][0]["horizons"])


def test_trade_signal_review_api_returns_review_payload(monkeypatch):
    from app.api import signals as api_signals

    monkeypatch.setattr(
        api_signals,
        "review_trade_signal_history",
        lambda stock_code, **kwargs: {
            "stock_code": stock_code,
            "review_version": "trade_signal_review_rule_v1",
            "horizons": [5, 10, 20],
            "snapshot_count": 1,
            "review_count": 3,
            "coverage_status": "passed",
            "snapshots": [],
            "by_action": [],
        },
    )

    response = TestClient(app).get("/api/v2/signals/stocks/000001/trade-score/review?domain_id=demo")

    assert response.status_code == 200
    payload = response.json()
    assert payload["ok"] is True
    assert payload["data"]["review_version"] == "trade_signal_review_rule_v1"
