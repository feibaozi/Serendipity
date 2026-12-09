from app.db import connection
import pytest
from app.themes import stage_batch
from app.main import app
from app.themes.stages import compute_theme_stage, list_theme_stage_snapshots, persist_theme_stage_snapshot
from fastapi.testclient import TestClient


@pytest.fixture(autouse=True)
def domain_configuration(monkeypatch):
    from app.object_graph import service
    monkeypatch.setattr(service, "domain_context", lambda _: ([{"node_id": "theme-a"}], "test-config"))


def _score(date_value: str, score: float, snapshot_id: str) -> dict:
    return {
        "snapshot_date": date_value,
        "snapshot_id": snapshot_id,
        "total_score": score,
        "source_quality": {"config_hash": "test-config", "source_ids": ["theme_score_snapshot_v2"], "missing_factor_ids": []},
    }


def test_theme_stage_is_explainable_and_historical():
    result = compute_theme_stage(
        [_score("2026-08-01", 60, "s1"), _score("2026-08-08", 70, "s2")],
        as_of="2026-08-08",
    )
    assert result["stage_label"] == "主线"
    assert result["features"]["momentum_5d"] == 10
    assert result["source_quality"]["quality_status"] == "passed"
    assert all(ref["type"] == "theme_score_snapshot" for ref in result["evidence_refs"])
    assert all(ref.get("snapshot_date", "9999") <= "2026-08-08" for ref in result["evidence_refs"] if ref["type"] == "theme_score_snapshot")


def test_theme_stage_marks_history_warmup_when_lookback_is_missing():
    result = compute_theme_stage([_score("2026-08-08", 70, "s1")], as_of="2026-08-08")

    assert result["source_quality"]["quality_state"] == "warmup"
    assert "theme_score_history_5d" in result["source_quality"]["missing_items"]


def test_theme_stage_snapshot_is_idempotent_and_scope_isolated(monkeypatch, tmp_path):
    monkeypatch.setattr(connection, "get_v2_db_path", lambda: tmp_path / "theme-stage.db")
    stage = compute_theme_stage([_score("2026-08-08", 70, "s1"), _score("2026-08-09", 72, "s2")], as_of="2026-08-09")
    first = persist_theme_stage_snapshot("demo", "theme-a", "Theme A", stage, score_version="theme_mainline_dynamic_v3")
    second = persist_theme_stage_snapshot("demo", "theme-a", "Theme A", stage, score_version="theme_mainline_dynamic_v3")
    scoped = persist_theme_stage_snapshot("demo", "theme-a", "Theme A", stage, score_version="theme_mainline_dynamic_v3", universe_snapshot_id="scope-a")
    assert first["stage_snapshot_id"] == second["stage_snapshot_id"]
    assert scoped["stage_snapshot_id"] != first["stage_snapshot_id"]
    assert list_theme_stage_snapshots("demo", "theme-a")["snapshot_count"] == 1
    assert list_theme_stage_snapshots("demo", "theme-a", universe_snapshot_id="scope-a")["snapshot_count"] == 1


def test_theme_stage_snapshot_version_isolated(monkeypatch, tmp_path):
    monkeypatch.setattr(connection, "get_v2_db_path", lambda: tmp_path / "theme-stage-version.db")
    stage = compute_theme_stage([_score("2026-08-09", 72, "s1")], as_of="2026-08-09")
    with pytest.raises(ValueError, match="score_version_mismatch"):
        persist_theme_stage_snapshot("demo", "theme-a", "Theme A", stage, score_version="theme_mainline_dynamic_v0")
    current = persist_theme_stage_snapshot("demo", "theme-a", "Theme A", stage, score_version="theme_mainline_dynamic_v3")

    assert current["stage_snapshot_id"]
    history = list_theme_stage_snapshots("demo", "theme-a")
    assert history["snapshot_count"] == 1
    assert history["snapshots"][0]["score_version"] == "theme_mainline_dynamic_v3"


def test_theme_stage_batch_reads_history_across_date_scopes(monkeypatch):
    captured = {}
    monkeypatch.setattr(
        stage_batch,
        "list_domain_themes",
        lambda domain_id, stock_limit=1: {"data": {"themes": [{"theme_id": "theme-a", "theme_name": "Theme A", "stock_count": 1}]}},
    )
    monkeypatch.setattr(
        stage_batch,
        "list_theme_score_history_as_of",
        lambda *args, **kwargs: {
            "target_scope_match": True,
            "snapshots": [
                _score("2026-09-03", 61, "old"),
                _score("2026-09-09", 64, "new"),
                _score("2026-09-10", 66, "target"),
            ],
        },
    )
    monkeypatch.setattr(
        stage_batch,
        "compute_theme_stage",
        lambda history, as_of: captured.update({"history": history, "as_of": as_of}) or {
            "quality_status": "passed",
            "source_quality": {"quality_state": "passed"},
        },
    )
    monkeypatch.setattr(
        stage_batch,
        "persist_theme_stage_snapshot",
        lambda *args, **kwargs: {"stage_label": "观察", "snapshot_date": "2026-09-10", "stage_snapshot_id": "stage-1"},
    )

    result = stage_batch.run_theme_stage_snapshot_batch(
        domain_ids=["demo"],
        universe_snapshot_id="scope-target",
        as_of="2026-09-10",
    )

    assert result["status"] == "succeeded"
    assert captured["as_of"] == "2026-09-10"
    assert [row["snapshot_date"] for row in captured["history"]] == [
        "2026-09-03", "2026-09-09", "2026-09-10"
    ]


def test_theme_stage_history_api_returns_latest_stage(monkeypatch, tmp_path):
    monkeypatch.setattr(connection, "get_v2_db_path", lambda: tmp_path / "theme-stage-api.db")
    stage = compute_theme_stage([_score("2026-08-08", 70, "s1")], as_of="2026-08-08")
    persist_theme_stage_snapshot("demo", "theme-a", "Theme A", stage, score_version="theme_mainline_dynamic_v3")
    response = TestClient(app).get("/api/v2/domains/demo/themes/theme-a/stage-history")
    assert response.status_code == 200
    payload = response.json()
    assert payload["ok"] is True
    assert payload["data"]["latest"]["stage_label"] == "观察"
