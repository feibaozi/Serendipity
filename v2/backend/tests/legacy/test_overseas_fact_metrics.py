from pathlib import Path

from app.data_history.overseas_fact_metrics import (
    calculate_overseas_metrics,
    get_overseas_fact_metrics,
    materialize_overseas_fact_metrics,
)
from app.db import connection


def _observations(count: int = 25) -> list[dict[str, object]]:
    return [
        {
            "trade_date": f"2026-08-{index + 1:02d}",
            "series_id": "TEST",
            "series_name": "测试序列",
            "source_id": "test/source",
            "value": 100 + index,
        }
        for index in range(count)
    ]


def test_calculate_metrics_uses_observation_order_without_calendar_padding():
    rows = calculate_overseas_metrics(
        _observations(),
        start_date="2026-08-01",
        end_date="2026-08-25",
    )

    assert len(rows) == 25
    assert rows[0]["change_1d_pct"] is None
    assert rows[0]["moving_avg_20"] is None
    assert rows[4]["change_5d_pct"] is None
    assert rows[5]["change_5d_pct"] is not None
    assert rows[19]["moving_avg_20"] is not None
    assert rows[-1]["trend_label"] == "uptrend"
    assert rows[-1]["calculation"]["observation_calendar"] == "source_observed"


def test_materialize_metrics_is_idempotent_and_queryable(monkeypatch, tmp_path: Path):
    monkeypatch.setattr(connection, "get_v2_db_path", lambda: tmp_path / "metrics.db")
    from app.db.connection import get_conn, init_db

    init_db()
    conn = get_conn()
    try:
        for index in range(25):
            conn.execute(
                """
                INSERT INTO overseas_commodity_daily_v2
                (trade_date,series_id,series_name,open,high,low,close,volume,position,settlement,
                 value_unit,source_id,fetched_at,data_version,quality_status,raw_hash,raw_json)
                VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
                """,
                (
                    f"2026-08-{index + 1:02d}", "GC", "COMEX黄金", None, None, None,
                    100 + index, None, None, None, "source_native", "test/source",
                    "2026-09-01T00:00:00+00:00", "test", "passed", f"hash-{index}", "{}",
                ),
            )
        conn.commit()
    finally:
        conn.close()

    first = materialize_overseas_fact_metrics("2026-08-01", "2026-08-25")
    second = materialize_overseas_fact_metrics("2026-08-01", "2026-08-25")
    assert first["rows_written"] == 25
    assert second["rows_written"] == 25
    assert second["status"] == "partial"
    assert second["partial_rows"] == 19

    result = get_overseas_fact_metrics("2026-08-01", "2026-08-25", series_id="GC")
    assert result["status"] == "passed"
    assert result["row_count"] == 25
    assert result["by_series"]["GC"][-1]["moving_avg_20"] is not None


def test_materialize_metrics_blocks_without_source_observations(monkeypatch, tmp_path: Path):
    monkeypatch.setattr(connection, "get_v2_db_path", lambda: tmp_path / "empty-metrics.db")
    result = materialize_overseas_fact_metrics("2026-08-01", "2026-08-02")
    assert result["status"] == "blocked"
    assert result["quality_state"] == "no_source_observations"
