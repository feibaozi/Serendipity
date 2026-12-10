from pathlib import Path

from app.data_history.overseas_fact_linkage import materialize_overseas_fact_context_links
from app.data_history.overseas_fact_replay import inspect_overseas_fact_replay_readiness
from app.db import connection


def _seed_metrics(monkeypatch, tmp_path: Path) -> None:
    monkeypatch.setattr(connection, "get_v2_db_path", lambda: tmp_path / "replay.db")
    from app.db.connection import get_conn, init_db

    init_db()
    conn = get_conn()
    try:
        conn.executemany(
            """
            INSERT INTO overseas_fact_derived_daily_v2
            (trade_date,series_id,series_name,source_id,base_value,change_1d_pct,
             change_5d_pct,moving_avg_5,moving_avg_20,percentile_60,trend_label,
             lookback_observation_count,metric_version,quality_status,calculated_at,calculation_json)
            VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
            """,
            [
                (
                    trade_date, "DGS10", "美国10年期国债收益率", "test/source", value,
                    1.0, 2.0, value, value, 60.0, "range", 2,
                    "overseas_fact_metrics_v1", "passed", "2026-09-01T00:00:00+00:00", "{}",
                )
                for trade_date, value in (
                    ("2026-08-01", 4.1),
                    ("2026-08-02", 4.2),
                    ("2026-08-03", 4.3),
                )
            ],
        )
        conn.commit()
    finally:
        conn.close()


def test_replay_readiness_excludes_future_metric_and_link_rows(monkeypatch, tmp_path: Path):
    _seed_metrics(monkeypatch, tmp_path)
    materialize_overseas_fact_context_links("2026-08-01", "2026-08-03")

    result = inspect_overseas_fact_replay_readiness(
        "2026-08-01",
        "2026-08-03",
        as_of_date="2026-08-02",
    )

    assert result["status"] == "passed"
    assert result["cutoff_applied"] is True
    assert result["future_rows_returned"] == 0
    assert result["metric_rows_in_window"] == 3
    assert result["metric_rows_visible"] == 2
    assert result["metric_rows_excluded_future"] == 1
    assert result["link_rows_in_window"] == 6
    assert result["link_rows_visible"] == 4
    assert result["link_rows_excluded_future"] == 2
    assert result["latest_visible_metric_date"] == "2026-08-02"
    assert result["latest_visible_link_date"] == "2026-08-02"
    assert result["visible_targets"] == ["chain_node:pv_power_conversion_storage", "domain:solar_pv"]


def test_replay_readiness_blocks_without_pre_cutoff_metrics(monkeypatch, tmp_path: Path):
    monkeypatch.setattr(connection, "get_v2_db_path", lambda: tmp_path / "empty-replay.db")
    result = inspect_overseas_fact_replay_readiness(
        "2026-08-01",
        "2026-08-03",
        as_of_date="2026-08-02",
    )
    assert result["status"] == "blocked"
    assert result["quality_state"] == "missing_before_cutoff"
    assert result["blocking_reasons"] == ["overseas_fact_metrics_missing_before_cutoff"]


def test_replay_readiness_rejects_cutoff_before_window(monkeypatch, tmp_path: Path):
    monkeypatch.setattr(connection, "get_v2_db_path", lambda: tmp_path / "invalid-replay.db")
    try:
        inspect_overseas_fact_replay_readiness(
            "2026-08-02",
            "2026-08-03",
            as_of_date="2026-08-01",
        )
    except ValueError as exc:
        assert "on or after start_date" in str(exc)
    else:
        raise AssertionError("cutoff before start_date should be rejected")
