from pathlib import Path

from app.data_history.overseas_fact_linkage import (
    _known_targets,
    get_overseas_fact_context_links,
    materialize_overseas_fact_context_links,
    validate_context_registry,
)
from app.db import connection


def _seed_metrics(monkeypatch, tmp_path: Path) -> None:
    monkeypatch.setattr(connection, "get_v2_db_path", lambda: tmp_path / "linkage.db")
    from app.db.connection import get_conn, init_db

    init_db()
    conn = get_conn()
    try:
        rows = [
            ("2026-08-01", "DGS10", "美国10年期国债收益率", 4.1),
            ("2026-08-02", "DGS10", "美国10年期国债收益率", 4.2),
            ("2026-08-01", "GC", "COMEX黄金", 3400.0),
        ]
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
                    trade_date, series_id, series_name, "test/source", base_value,
                    1.0, 2.0, base_value, base_value, 60.0, "range", 2,
                    "overseas_fact_metrics_v1", "passed", "2026-09-01T00:00:00+00:00", "{}",
                )
                for trade_date, series_id, series_name, base_value in rows
            ],
        )
        conn.commit()
    finally:
        conn.close()


def test_context_registry_is_explicit_and_points_to_known_objects():
    result = validate_context_registry()
    assert result["version"] == "overseas_fact_context_v1"
    assert result["link_count"] == 2
    assert result["series_ids"] == ["DGS10"]


def test_context_target_types_keep_theme_and_chain_node_namespaces_separate(monkeypatch, tmp_path: Path):
    monkeypatch.setattr(connection, "get_v2_db_path", lambda: tmp_path / "targets.db")
    from app.db.connection import get_conn, init_db

    init_db()
    conn = get_conn()
    try:
        conn.execute(
            "INSERT INTO theme_score_snapshot_v2 "
            "(snapshot_id,domain_id,theme_id,score_version,snapshot_date,as_of,total_score,created_at,updated_at) "
            "VALUES (?,?,?,?,?,?,?,?,?)",
            ("test-theme", "solar_pv", "theme-test", "test", "2026-08-01", "2026-08-01", 1.0, "now", "now"),
        )
        conn.commit()
    finally:
        conn.close()

    targets = _known_targets()
    assert "theme-test" in targets["theme"]
    assert "theme-test" not in targets["chain_node"]


def test_context_linkage_is_idempotent_and_keeps_unmapped_series_normal(monkeypatch, tmp_path: Path):
    _seed_metrics(monkeypatch, tmp_path)

    first = materialize_overseas_fact_context_links("2026-08-01", "2026-08-02")
    second = materialize_overseas_fact_context_links("2026-08-01", "2026-08-02")

    assert first["status"] == "passed"
    assert first["quality_state"] == "mapped"
    assert first["metric_row_count"] == 3
    assert first["rows_written"] == 4
    assert first["mapped_series"] == ["DGS10"]
    assert first["unmapped_series"] == ["GC"]
    assert second["rows_written"] == 4

    result = get_overseas_fact_context_links("2026-08-01", "2026-08-02")
    assert result["status"] == "passed"
    assert result["row_count"] == 4
    assert result["links"][0]["target_type"] in {"domain", "chain_node"}
    assert result["links"][0]["evidence"]["observation_calendar"] == "source_observed"


def test_context_linkage_blocks_without_derived_metrics(monkeypatch, tmp_path: Path):
    monkeypatch.setattr(connection, "get_v2_db_path", lambda: tmp_path / "empty-linkage.db")
    result = materialize_overseas_fact_context_links("2026-08-01", "2026-08-02")
    assert result["status"] == "blocked"
    assert result["quality_state"] == "derived_metrics_missing"
