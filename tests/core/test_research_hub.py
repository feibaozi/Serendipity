from datetime import date


def setup_isolated_db(tmp_path, monkeypatch):
    from db import connection

    db_path = tmp_path / "serendipity.db"
    monkeypatch.setattr(connection, "get_db_path", lambda: str(db_path))
    connection.init_db()
    return connection.get_conn()


def test_decision_quality_summary_hydrates_theme_action_reviews(tmp_path, monkeypatch):
    from core.research_hub import get_decision_quality_summary, record_theme_action

    conn = setup_isolated_db(tmp_path, monkeypatch)
    conn.execute(
        """
        INSERT INTO theme_hot_score
            (date, domain_id, theme_name, total_score, score_limit_up, score_capital,
             score_catalyst, score_continuity, lifecycle_stage, consecutive_days)
        VALUES (?,?,?,?,?,?,?,?,?,?)
        """,
        ("2026-01-01", "solar_pv", "HJT", 80.0, 0, 0, 0, 0, "budding", 1),
    )
    conn.execute(
        """
        INSERT INTO theme_hot_score
            (date, domain_id, theme_name, total_score, score_limit_up, score_capital,
             score_catalyst, score_continuity, lifecycle_stage, consecutive_days)
        VALUES (?,?,?,?,?,?,?,?,?,?)
        """,
        ("2026-01-31", "solar_pv", "HJT", 96.0, 0, 0, 0, 0, "surging", 5),
    )
    conn.execute(
        """
        INSERT INTO theme_hot_score
            (date, domain_id, theme_name, total_score, score_limit_up, score_capital,
             score_catalyst, score_continuity, lifecycle_stage, consecutive_days)
        VALUES (?,?,?,?,?,?,?,?,?,?)
        """,
        ("2026-01-01", "solar_pv", "BC电池", 60.0, 0, 0, 0, 0, "budding", 1),
    )
    conn.execute(
        """
        INSERT INTO theme_hot_score
            (date, domain_id, theme_name, total_score, score_limit_up, score_capital,
             score_catalyst, score_continuity, lifecycle_stage, consecutive_days)
        VALUES (?,?,?,?,?,?,?,?,?,?)
        """,
        ("2026-01-31", "solar_pv", "BC电池", 90.0, 0, 0, 0, 0, "surging", 6),
    )
    conn.commit()
    conn.close()

    record_theme_action("HJT", "solar_pv", "promote_to_module2", action_date="2026-01-01")
    record_theme_action("BC电池", "solar_pv", "ignore", action_date="2026-01-01")

    summary = get_decision_quality_summary("solar_pv", lookback_days=3650)

    assert summary["promoted_count"] == 1
    assert summary["promoted_accuracy"] == 1.0
    assert summary["ignored_count"] == 1
    assert summary["ignored_accuracy"] == 0.0
    assert summary["missed_opportunities"] == 1
    assert {row["review_30d_label"] for row in summary["actions"]} == {"+20.0%", "+50.0%"}


def test_get_research_projects_enriches_latest_snapshot_and_last_action(tmp_path, monkeypatch):
    from core.research_hub import get_research_projects, record_theme_action, upsert_research_project

    conn = setup_isolated_db(tmp_path, monkeypatch)
    conn.execute(
        """
        INSERT INTO theme_hot_score
            (date, domain_id, theme_name, total_score, score_limit_up, score_capital,
             score_catalyst, score_continuity, lifecycle_stage, consecutive_days)
        VALUES (?,?,?,?,?,?,?,?,?,?)
        """,
        ("2026-02-01", "solar_pv", "钙钛矿", 72.0, 0, 0, 0, 0, "budding", 2),
    )
    conn.execute(
        """
        INSERT INTO theme_hot_score
            (date, domain_id, theme_name, total_score, score_limit_up, score_capital,
             score_catalyst, score_continuity, lifecycle_stage, consecutive_days)
        VALUES (?,?,?,?,?,?,?,?,?,?)
        """,
        ("2026-03-05", "solar_pv", "钙钛矿", 88.0, 0, 0, 0, 0, "surging", 8),
    )
    conn.commit()
    conn.close()

    upsert_research_project("钙钛矿", "solar_pv", created_date="2026-02-01")
    record_theme_action("钙钛矿", "solar_pv", "promote_to_module2", action_date="2026-02-01")

    projects = get_research_projects("solar_pv", include_archived=False)

    assert len(projects) == 1
    project = projects[0]
    assert project["theme_name"] == "钙钛矿"
    assert project["hot_score_latest"] == 88.0
    assert project["lifecycle_stage"] == "surging"
    assert project["last_action_type"] == "promote_to_module2"
    assert project["theme_return_30d"] == round((88.0 - 72.0) / 72.0, 4)


def test_get_research_projects_does_not_sync_basket_review_on_read(tmp_path, monkeypatch):
    from core import research_hub

    setup_isolated_db(tmp_path, monkeypatch)
    research_hub.upsert_research_project("HJT", "solar_pv", created_date="2026-02-01")

    replay_payload = {
        "theme_name": "HJT",
        "domain_id": "solar_pv",
        "status": "tracking",
        "current_basket_return": 0.08,
        "current_excess_return": 0.03,
        "current_max_drawdown": -0.05,
        "basket_return": None,
        "excess_return": None,
        "max_drawdown": None,
        "holding_days": 20,
        "days_elapsed": 5,
        "hot_score_at_anchor": 76.0,
        "lifecycle_at_anchor": "surging",
    }
    sync_calls = []

    monkeypatch.setattr(research_hub, "compute_theme_basket_replay", lambda *args, **kwargs: dict(replay_payload))
    monkeypatch.setattr(research_hub, "sync_basket_replay_to_project", lambda replay: sync_calls.append(dict(replay)))

    projects = research_hub.get_research_projects("solar_pv", include_archived=False)

    assert len(projects) == 1
    assert sync_calls == []
    assert projects[0]["basket_status"] == "tracking"
    assert projects[0]["current_basket_return"] == 0.08


def test_refresh_research_project_basket_replays_syncs_explicitly(tmp_path, monkeypatch):
    from core import research_hub

    setup_isolated_db(tmp_path, monkeypatch)
    research_hub.upsert_research_project("HJT", "solar_pv", created_date="2026-02-01")

    replay_payload = {
        "theme_name": "HJT",
        "domain_id": "solar_pv",
        "status": "tracking",
        "current_basket_return": 0.08,
        "current_excess_return": 0.03,
        "current_max_drawdown": -0.05,
        "basket_return": None,
        "excess_return": None,
        "max_drawdown": None,
        "holding_days": 20,
        "days_elapsed": 5,
        "hot_score_at_anchor": 76.0,
        "lifecycle_at_anchor": "surging",
    }
    sync_calls = []

    monkeypatch.setattr(research_hub, "compute_theme_basket_replay", lambda *args, **kwargs: dict(replay_payload))
    monkeypatch.setattr(research_hub, "sync_basket_replay_to_project", lambda replay: sync_calls.append(dict(replay)))

    result = research_hub.refresh_research_project_basket_replays("solar_pv", include_archived=False)

    assert result["ok"] is True
    assert result["synced"] == 1
    assert sync_calls == [replay_payload]

def test_get_bottleneck_score_timeseries_filters_latest_top_nodes(tmp_path, monkeypatch):
    from core.research_hub import get_bottleneck_score_timeseries

    conn = setup_isolated_db(tmp_path, monkeypatch)
    rows = [
        ("2026-07-10", "solar_pv", "??", "poly", "???", 80.0, 1, "{}"),
        ("2026-07-10", "solar_pv", "??", "wafer", "??", 60.0, 2, "{}"),
        ("2026-07-11", "solar_pv", "??", "poly", "???", 82.0, 1, "{}"),
        ("2026-07-11", "solar_pv", "??", "cell", "???", 70.0, 2, "{}"),
        ("2026-07-11", "solar_pv", "??", "wafer", "??", 61.0, 3, "{}"),
    ]
    conn.executemany(
        """
        INSERT INTO bottleneck_ranking
            (date, domain_id, theme_name, node_id, node_name, total_score, rank_position, score_breakdown)
        VALUES (?,?,?,?,?,?,?,?)
        """,
        rows,
    )
    conn.commit()
    conn.close()

    top_rows = get_bottleneck_score_timeseries("solar_pv", top_n=2, lookback_days=3650)
    assert {row["node_id"] for row in top_rows} == {"poly", "cell"}
    assert [row["date"] for row in top_rows if row["node_id"] == "poly"] == ["2026-07-10", "2026-07-11"]

    filtered_rows = get_bottleneck_score_timeseries("solar_pv", node_ids=["wafer"], lookback_days=3650)
    assert {row["node_id"] for row in filtered_rows} == {"wafer"}

