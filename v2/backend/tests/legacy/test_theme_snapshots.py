from app.db import connection
import pytest
from app.db.connection import get_conn, init_db
from app.themes.score_history import normalize_theme_score_history_snapshot
from app.themes.snapshots import (
    list_theme_score_history_as_of,
    list_theme_score_snapshots,
    persist_theme_score_snapshot,
)


@pytest.fixture(autouse=True)
def domain_configuration(monkeypatch):
    from app.object_graph import service
    monkeypatch.setattr(service, "domain_context", lambda _: ([{"node_id": "leaf"}, {"node_id": "theme-a"}], "test-config"))


def _score(total_score: float, as_of: str = "2026-08-02T10:00:00+00:00"):
    return {
        "score_type": "theme_mainline",
        "score_version": "theme_mainline_dynamic_v3",
        "score_schema_version": "score_v2_protocol_v1",
        "as_of": as_of,
        "total_score": total_score,
        "rating": "watch",
        "factors": [{"factor_id": "news_policy_heat", "score": 75, "weight": 0.08}],
        "source_quality": {"config_hash": "test-config", "evidence_count": 2, "source_ids": ["news_source"]},
    }


def test_theme_score_snapshot_upserts_one_row_per_day(monkeypatch, tmp_path):
    monkeypatch.setattr(connection, "get_v2_db_path", lambda: tmp_path / "snapshot_test.db")
    theme = {"theme_id": "leaf", "theme_name": "Leaf Theme"}

    first = persist_theme_score_snapshot("demo", theme, _score(61))
    second = persist_theme_score_snapshot("demo", theme, _score(72, "2026-08-02T15:00:00+00:00"))
    history = list_theme_score_snapshots("demo", "leaf")

    assert first["snapshot_id"] == second["snapshot_id"]
    assert history["snapshot_count"] == 1
    assert history["snapshots"][0]["total_score"] == 72
    assert history["snapshots"][0]["score"]["factors"][0]["factor_id"] == "news_policy_heat"
    assert history["snapshots"][0]["source_quality"]["evidence_count"] == 2


def test_theme_score_quality_exposes_source_evidence(monkeypatch, tmp_path):
    monkeypatch.setattr(connection, "get_v2_db_path", lambda: tmp_path / "snapshot_quality_test.db")
    from app.themes.snapshots import get_theme_score_snapshot_quality

    persist_theme_score_snapshot("demo", {"theme_id": "leaf", "theme_name": "Leaf Theme"}, _score(61))
    quality = get_theme_score_snapshot_quality()

    assert quality["source_count"] == 1
    assert quality["source_ids"] == ["news_source"]
    assert quality["evidence_count"] == 2


def test_theme_score_snapshot_history_is_chronological(monkeypatch, tmp_path):
    monkeypatch.setattr(connection, "get_v2_db_path", lambda: tmp_path / "snapshot_history_test.db")
    theme = {"theme_id": "leaf", "theme_name": "Leaf Theme"}

    persist_theme_score_snapshot("demo", theme, _score(60, "2026-08-01T10:00:00+00:00"))
    persist_theme_score_snapshot("demo", theme, _score(70, "2026-08-02T10:00:00+00:00"))
    persist_theme_score_snapshot("demo", theme, _score(80, "2026-08-03T10:00:00+00:00"))
    history = list_theme_score_snapshots("demo", "leaf", limit=2)

    assert [row["snapshot_date"] for row in history["snapshots"]] == ["2026-08-02", "2026-08-03"]
    assert [row["total_score"] for row in history["snapshots"]] == [70, 80]


def test_theme_score_history_preserves_scope_per_trade_date(monkeypatch, tmp_path):
    monkeypatch.setattr(connection, "get_v2_db_path", lambda: tmp_path / "scoped_history.db")
    init_db()
    conn = get_conn()
    try:
        for snapshot_date, scope, score in [
            ("2026-09-02", None, 60),
            ("2026-09-03", "scope-old", 61),
            ("2026-09-04", "scope-old-2", 62),
            ("2026-09-07", "scope-new", 63),
            ("2026-09-08", "scope-new-2", 64),
            ("2026-09-09", "scope-new-3", 65),
            ("2026-09-10", "scope-target", 66),
        ]:
            conn.execute(
                """
                INSERT INTO theme_score_snapshot_v2
                (snapshot_id, domain_id, theme_id, theme_name, score_type,
                 score_version, score_schema_version, universe_snapshot_id,
                 scope_status, snapshot_date, as_of, total_score, rating,
                 score_json, source_quality_json, created_at, updated_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    f"snapshot-{snapshot_date}", "demo", "theme-a", "Theme A",
                    "theme_mainline", "theme_mainline_dynamic_v3", "score_v2_protocol_v1",
                    scope, "verified", snapshot_date, f"{snapshot_date}T10:00:00+08:00",
                    score, "watch", "{}", '{"config_hash":"test-config","source_ids":["test"]}',
                    f"{snapshot_date}T10:00:00+08:00", f"{snapshot_date}T10:00:00+08:00",
                ),
            )
        conn.commit()
    finally:
        conn.close()

    history = list_theme_score_history_as_of(
        "demo",
        "theme-a",
        as_of="2026-09-10",
        target_universe_snapshot_id="scope-target",
    )

    assert history["scope_mode"] == "per_trade_date"
    assert history["target_scope_match"] is True
    assert [row["snapshot_date"] for row in history["snapshots"]] == [
        "2026-09-03", "2026-09-04", "2026-09-07", "2026-09-08", "2026-09-09", "2026-09-10"
    ]
    assert [row["universe_snapshot_id"] for row in history["snapshots"]] == [
        "scope-old", "scope-old-2", "scope-new", "scope-new-2", "scope-new-3", "scope-target"
    ]


def _history_snapshot(industrial: object, market: object, total: object = 70):
    return {
        "total_score": total,
        "score": {
            "components": {
                "industrial_logic": {"total_score": industrial},
                "market_confirmation": {"total_score": market},
            }
        },
    }


def test_theme_score_history_normalizes_four_quadrants():
    cases = [
        (70, 70, "confirmed_mainline"),
        (60, 59.9, "logic_ahead"),
        (59.9, 60, "market_ahead"),
        (59.9, 59.9, "weak"),
    ]
    for industrial, market, expected in cases:
        result = normalize_theme_score_history_snapshot(_history_snapshot(industrial, market))
        assert result["quadrant"]["key"] == expected
        assert result["history_quality_status"] == "passed"
        assert result["score_axes"]["industrial_logic"]["score"] == industrial
        assert result["score_axes"]["market_confirmation"]["score"] == market


def test_theme_score_history_does_not_fabricate_missing_component():
    result = normalize_theme_score_history_snapshot(_history_snapshot(None, 72))

    assert result["quadrant"]["key"] == "insufficient_data"
    assert result["history_quality_status"] == "partial"
    assert result["score_axes"]["industrial_logic"] == {"score": None, "available": False}
    assert result["score_axes"]["market_confirmation"]["score"] == 72


def test_persisted_history_exposes_component_axes_and_quadrant(monkeypatch, tmp_path):
    monkeypatch.setattr(connection, "get_v2_db_path", lambda: tmp_path / "snapshot_axes_test.db")
    score = _score(74)
    score["components"] = {
        "industrial_logic": {"total_score": 68},
        "market_confirmation": {"total_score": 74},
    }

    persist_theme_score_snapshot("demo", {"theme_id": "leaf", "theme_name": "Leaf Theme"}, score)
    history = list_theme_score_snapshots("demo", "leaf")
    snapshot = history["snapshots"][0]

    assert snapshot["score_axes"]["industrial_logic"]["score"] == 68
    assert snapshot["score_axes"]["market_confirmation"]["score"] == 74
    assert snapshot["quadrant"]["key"] == "confirmed_mainline"
    assert history["history_view_version"] == "theme_score_history_view_v1"
