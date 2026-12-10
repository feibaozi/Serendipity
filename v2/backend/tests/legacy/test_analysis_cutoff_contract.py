from datetime import datetime

import pytest


def test_daily_cutoff_is_aware_canonical_and_cannot_change_target_day():
    from app.scoring.context import analysis_cutoff_for_date

    assert analysis_cutoff_for_date("2026-09-10", "2026-09-10T16:00:00+08:00") == "2026-09-10T08:00:00+00:00"
    assert analysis_cutoff_for_date("2026-09-10") == "2026-09-10T15:59:59+00:00"
    for value in ("2026-09-10T16:00:00", "2026-09-11T16:00:00+08:00"):
        with pytest.raises(ValueError):
            analysis_cutoff_for_date("2026-09-10", value)


def test_snapshot_day_uses_market_timezone_not_utc_prefix():
    from app.themes.snapshots import _snapshot_date
    assert _snapshot_date("2026-09-09T19:00:00+00:00") == "2026-09-10"
    with pytest.raises(ValueError, match="timezone"):
        _snapshot_date("2026-09-10T03:00:00")


@pytest.mark.parametrize("observed", ["2026-09-12T16:00:00+08:00", "2026-09-14T10:00:00+08:00"])
def test_daily_signal_cannot_overwrite_prior_session_from_later_observation(observed):
    from app.signals.trade_execution import persist_trade_signal_snapshot

    score = {"total_score": 65, "as_of": observed, "evaluation_context": {"trade_date": "2026-09-11"}}
    with pytest.raises(ValueError, match="same_observation_trade_date"):
        persist_trade_signal_snapshot("000001", score)


def test_all_quantitative_handlers_pass_same_cutoff_and_scope(monkeypatch):
    from app.scheduler import runs

    captured = []
    for name in ("run_theme_score_snapshot_batch", "run_trade_signal_snapshot_batch",
                 "run_theme_stage_snapshot_batch", "run_chain_opportunity_snapshot_batch"):
        monkeypatch.setattr(runs, name, lambda **kwargs: captured.append(kwargs) or {"status": "succeeded"})
    config = {"analysis_as_of_date": "2026-09-10", "analysis_universe_snapshot_id": "u-1",
              "analysis_cutoff": "2026-09-10T08:00:00+00:00", "persist_stock_scores": False}
    for handler in (runs._run_theme_score_snapshot_update, runs._run_trade_signal_snapshot_update,
                    runs._run_theme_stage_snapshot_update, runs._run_chain_opportunity_snapshot_update):
        handler(config)
    assert len(captured) == 4
    assert all(item["analysis_cutoff"] == config["analysis_cutoff"] for item in captured)
    assert all(item["universe_snapshot_id"] == "u-1" for item in captured)


def test_analysis_binding_cannot_silently_switch_requested_date():
    from app.scheduler.runs import _bind_analysis_scope

    config = {"analysis_as_of_date": "2026-09-10"}
    result = _bind_analysis_scope(config, {"trade_date": "2026-09-09"})
    assert result["status"] == "blocked"
    assert result["error_code"] == "analysis_target_date_mismatch"
    assert config["analysis_as_of_date"] == "2026-09-10"


def test_retry_preserves_both_collection_and_analysis_cutoffs():
    from app.scheduler import runs

    original = runs.create_daily_run(symbols=[], profile="analysis_snapshot", end_date="2026-09-10",
                                    task_names=["theme_score_snapshot_update"])
    config = {**original["config"], "analysis_cutoff": "2026-09-10T08:00:00+00:00",
              "news_source_cutoff_at": "2026-09-10T07:30:00+00:00"}
    runs._update_run(original["run_id"], status="failed", config_json=config)
    retried = runs.retry_daily_run(original["run_id"])
    assert retried["config"]["analysis_cutoff"] == config["analysis_cutoff"]
    assert retried["config"]["news_source_cutoff_at"] == config["news_source_cutoff_at"]


@pytest.mark.parametrize('target_today', [True, False])
def test_explicit_historical_retry_preserves_cutoff_even_today(target_today):
    from datetime import timedelta, timezone
    from zoneinfo import ZoneInfo
    from app.scheduler import runs

    now = datetime.now(timezone.utc)
    target = now.astimezone(ZoneInfo('Asia/Shanghai')).date().isoformat() if target_today else '2026-09-10'
    cutoff = (now - timedelta(seconds=30)).isoformat() if target_today else '2026-09-10T08:00:00+00:00'
    original = runs.create_daily_run(symbols=[], profile='analysis_snapshot', end_date=target,
        task_names=[runs.STANDARD_NEWS_TASK, 'market_environment_update'],
        analysis_cutoff=cutoff, news_source_cutoff_at=cutoff, collected_news_ids=[])
    runs._update_run(original['run_id'], status='partial')
    retried = runs.retry_daily_run(original['run_id'])
    assert retried['config']['analysis_cutoff'] == cutoff
    assert retried['config']['text_observation_mode'] == 'historical'
    assert retried['config']['text_observation_cutoff'] == cutoff
    assert retried['config']['news_source_cutoff_at'] == cutoff
    assert retried['config']['collected_news_ids'] == []


@pytest.fixture
def brief_world(tmp_path, monkeypatch):
    from app.db.connection import get_conn, init_db
    from app.object_graph import service
    from test_daily_research_brief import _seed_daily_brief

    monkeypatch.setattr(service, "domain_context", lambda _: ([{"node_id": "theme-a"}, {"node_id": "node-a"}], "current-config"))
    init_db()
    conn = get_conn()
    _seed_daily_brief(conn)
    from app.scoring.market_environment import MARKET_ENVIRONMENT_SCORE_VERSION
    conn.execute("UPDATE market_environment_snapshot_v2 SET score_version=?", (MARKET_ENVIRONMENT_SCORE_VERSION,))
    for table in ("theme_score_snapshot_v2", "theme_stage_snapshot_v2", "chain_opportunity_snapshot_v2"):
        conn.execute(f"UPDATE {table} SET source_quality_json=?", ('{"config_hash":"current-config"}',))
        conn.execute(f"UPDATE {table} SET universe_snapshot_id='u-prev' WHERE snapshot_date='2026-08-17'")
    conn.execute("UPDATE theme_stage_snapshot_v2 SET stage_version='theme_stage_rule_v2'")
    conn.execute("UPDATE chain_opportunity_snapshot_v2 SET score_version='chain_opportunity_rule_v2'")
    conn.commit()
    yield conn
    conn.close()


def test_brief_selects_valid_row_before_latest_and_respects_exact_cutoff(brief_world):
    from app.research.daily_brief import _theme_rows

    conn = brief_world
    conn.execute("INSERT INTO theme_score_snapshot_v2 SELECT "
                 "'wrong-latest',domain_id,theme_id,theme_name,score_type,score_version,score_schema_version,"
                 "'wrong-universe',scope_status,snapshot_date,as_of,99,rating,score_json,source_quality_json,"
                 "created_at,'2026-08-18T23:00:00+08:00' FROM theme_score_snapshot_v2 WHERE snapshot_id='theme-1'")
    conn.commit()
    rows = _theme_rows(conn, "2026-08-18", "demo", as_of="2026-08-18T16:00:00+08:00")
    assert [row["snapshot_id"] for row in rows] == ["theme-1"]
    assert _theme_rows(conn, "2026-08-18", "demo", as_of="2026-08-18T15:00:00+08:00") == []
    conn.execute("UPDATE theme_score_snapshot_v2 SET source_quality_json='{}' WHERE snapshot_id='theme-1'")
    assert _theme_rows(conn, "2026-08-18", "demo", as_of="2026-08-18T16:00:00+08:00") == []


def test_brief_does_not_borrow_prior_day_or_retired_environment(brief_world):
    from app.research.daily_brief import _latest_market_environment

    assert _latest_market_environment(brief_world, "2026-08-19") is None
    brief_world.execute("UPDATE market_environment_snapshot_v2 SET score_version='retired'")
    assert _latest_market_environment(brief_world, "2026-08-18") is None
