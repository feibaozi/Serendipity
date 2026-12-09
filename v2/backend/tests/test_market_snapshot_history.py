from pathlib import Path

from fastapi.testclient import TestClient

from app.data_history.market_snapshot import (
    get_market_snapshot_quality,
    list_market_snapshots,
    upsert_market_snapshot,
)
from app.db import connection
from app.main import app
from app.scheduler import runs as scheduler_runs


def _use_temp_db(monkeypatch, tmp_path: Path) -> None:
    monkeypatch.setattr(connection, "get_v2_db_path", lambda: tmp_path / "snapshot.db")


def _snapshot():
    return {
        "snapshot_at": "2026-08-01T17:35:00+08:00",
        "status": "passed",
        "market_breadth": {"up_count": 3200, "down_count": 1800, "amount": 603100000000},
        "sector_leaders": [{"sector_name": "AI Hardware", "pct_change": 3.2}],
        "watch_quotes": [{"stock_code": "000001", "price": 10.5}],
        "source_summary": [{"label": "market_breadth", "source_id": "fake/spot"}],
        "quality_flags": [],
    }


def test_market_snapshot_upsert_is_idempotent_and_queryable(monkeypatch, tmp_path):
    _use_temp_db(monkeypatch, tmp_path)
    first = upsert_market_snapshot(_snapshot())
    second = upsert_market_snapshot(_snapshot())

    rows = list_market_snapshots(limit=10)
    quality = get_market_snapshot_quality()

    assert first["snapshot_id"] == second["snapshot_id"]
    assert len(rows) == 1
    assert rows[0]["trade_date"] == "2026-08-01"
    assert rows[0]["market_breadth"]["up_count"] == 3200
    assert quality["row_count"] == 1
    assert quality["date_count"] == 1
    assert quality["non_passed_count"] == 0
    assert quality["source_count"] == 1
    assert quality["source_ids"] == ["fake/spot"]


def test_market_snapshot_exposes_sector_source_from_saved_evidence(monkeypatch, tmp_path):
    _use_temp_db(monkeypatch, tmp_path)
    snapshot = _snapshot()
    snapshot["sector_source_id"] = "choice/sector"
    snapshot["source_summary"] = [
        {"label": "sector_daily", "source_id": "derived/sector_daily_canonical_v1", "sector_source_id": "choice/sector"},
    ]

    saved = upsert_market_snapshot(snapshot)
    rows = list_market_snapshots(limit=10)

    assert saved["sector_source_id"] == "choice/sector"
    assert rows[0]["sector_source_id"] == "choice/sector"


def test_market_snapshot_history_api(monkeypatch, tmp_path):
    _use_temp_db(monkeypatch, tmp_path)
    client = TestClient(app)

    written = client.post(
        "/api/v2/history/market-snapshots?snapshot_type=close",
        json=_snapshot(),
    )
    read = client.get("/api/v2/history/market-snapshots?start_date=2026-08-01")
    quality = client.get("/api/v2/history/quality/market-snapshot")
    overview = client.get("/api/v2/history/quality/overview")

    assert written.status_code == 200
    assert written.json()["data"]["trade_date"] == "2026-08-01"
    assert read.json()["data"]["snapshots"][0]["trade_date"] == "2026-08-01"
    assert quality.json()["data"]["row_count"] == 1
    assert overview.json()["data"]["tables"]["market_snapshot_daily_v2"]["date_count"] == 1


def test_market_snapshot_update_task_persists_degraded_snapshot(monkeypatch, tmp_path):
    _use_temp_db(monkeypatch, tmp_path)
    captured = {}

    def build_snapshot(**kwargs):
        captured.update(kwargs)
        return {
            "ok": True,
            "data": {**_snapshot(), "status": "degraded", "quality_flags": ["partial_snapshot"]},
        }

    monkeypatch.setattr(scheduler_runs, "build_market_snapshot", build_snapshot)
    result = scheduler_runs._run_market_snapshot_update()
    assert result["status"] == "degraded"
    assert result["trade_date"] == "2026-08-01"
    assert captured["sector_source_id"] == "choice/sector"
    assert get_market_snapshot_quality()["row_count"] == 1
