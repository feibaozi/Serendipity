"""Isolated creation-to-text-to-quantitative consumption; all model/source calls are fixtures."""
from datetime import datetime, timezone
from zoneinfo import ZoneInfo

from test_object_creation import world as creation_world, api_draft, client


def test_created_domain_standard_news_and_daily_quantitative_brief_share_context(creation_world, monkeypatch):
    from app.db.connection import get_conn
    from app.object_graph.service import domain_context
    from app.object_graph.workflow import domain_graph_readiness
    from app.data_history.news import upsert_news_records
    from app.news_policy.daily import run_daily_news
    from test_standard_news_daily import executors
    from test_matching_network import Encoder
    from app.themes import service, batch_snapshots
    from app.stock_research import evaluation
    from app.themes.stages import compute_theme_stage, persist_theme_stage_snapshot
    from app.themes.snapshots import list_theme_score_history_as_of
    from app.themes.opportunities import list_chain_opportunities, persist_chain_opportunity_snapshot
    from app.scoring.market_environment import MARKET_ENVIRONMENT_SCORE_VERSION
    from app.research.daily_brief import build_daily_research_brief
    from app.scoring.context import analysis_cutoff_for_date

    root, _ = creation_world
    yaml_text, chain_text = api_draft()
    saved = client().post("/domains/config/save", json={"domain_id": "demo_domain",
        "domain_yaml": yaml_text, "chain_json": chain_text, "origin_type": "direct_creation"}).json()
    assert saved["data"]["saved"]
    assert domain_graph_readiness("demo_domain")["status"] == "ready"
    day = datetime.now(ZoneInfo("Asia/Shanghai")).date().isoformat()
    upsert_news_records([{"title": "Memory", "summary": "An event occurred.",
                         "published_at": day + "T00:00:00+08:00"}], source_id="fixture")
    conn = get_conn()
    try:
        news = run_daily_news(conn, source_cutoff=datetime.now(timezone.utc), archive_root=root / "archive",
                              executors=executors(), tagger=lambda _: [], encoder=Encoder())
        assert news["status"] == "complete", news
        assert news["related_count"] > 0
        frozen = [tuple(row) for row in conn.execute("SELECT * FROM news_standard_reading_v2")]
        def forbidden(_):
            raise AssertionError("successful judgment repeated")
        repeated = run_daily_news(conn, source_cutoff=datetime.now(timezone.utc), archive_root=root / "archive",
                                  executors=executors(**{name: forbidden for name in ("source", "eligibility", "shared", "screening", "reading")}),
                                  tagger=lambda _: [], encoder=Encoder())
        assert repeated["status"] == "complete"
        assert frozen == [tuple(row) for row in conn.execute("SELECT * FROM news_standard_reading_v2")]
        cutoff = analysis_cutoff_for_date(day)
        quant_cutoff = datetime.fromisoformat(cutoff).replace(microsecond=0).isoformat()
        nodes, config_hash = domain_context("demo_domain")
        leaf = next(node for node in nodes if int(node.get("layer") or 0) >= 2 and node.get("a_share_tickers"))
        code = str(leaf["a_share_tickers"][0]).split(".")[0]
        conn.execute("INSERT INTO market_universe_snapshot_v2 "
                     "(snapshot_id,rule_id,rule_version,market,as_of_date,built_at,status,quality_status,state_quality_status) "
                     "VALUES ('u-e2e','BACKTEST_A','v1','A_SHARE',?,?,'completed','verified','verified')", (day, cutoff))
        conn.execute("INSERT INTO market_universe_member_v2 "
                     "(snapshot_id,entity_id,stock_code,canonical_name,is_included,is_tradable,eligibility_status,quality_status,state_quality_status) "
                     "VALUES ('u-e2e','fixture-entity',?,'Fixture',1,1,'eligible','verified','verified')", (code,))
        conn.execute("INSERT INTO market_environment_snapshot_v2 "
                     "(snapshot_id,trade_date,as_of,score_version,total_score,regime_label,quality_status,created_at,updated_at) "
                     "VALUES ('env-e2e',?,?,?,65,'fixture','partial',?,?)", (day, quant_cutoff, MARKET_ENVIRONMENT_SCORE_VERSION, cutoff, cutoff))
        conn.commit()
    finally:
        conn.close()
    monkeypatch.setattr(service, "build_fact_score_summary", lambda *a, **k: {"status": "missing", "scores": []})
    from app.news_policy import service as news_service
    import pytest
    monkeypatch.setattr(news_service, "build_news_policy_feed", lambda **_: pytest.fail("quantitative stage fetched news again"))
    monkeypatch.setattr(evaluation, "_trade_date_at", lambda _: day)
    monkeypatch.setattr(evaluation, "_local_profile", lambda symbol, cutoff, trade_date, lookback: {"ok": True, "data": {
        "symbol": symbol, "identity": {"stock_code": symbol, "stock_name": "Fixture"},
        "daily_summary": {"latest_date": day}, "source_summary": [], "quote": {},
        "financial_summary": {}, "quality_flags": []}})
    target = leaf["node_id"]
    kwargs = dict(fact_date=day, universe_snapshot_id="u-e2e", analysis_cutoff=cutoff, stock_limit=1)
    quant = batch_snapshots._snapshot_one("demo_domain", target, persist_stock_scores=True,
                                         persist_trade_signals=False, **kwargs)
    assert quant["status"] in {"succeeded", "partial"}, quant
    history = list_theme_score_history_as_of("demo_domain", target, as_of=day, analysis_cutoff=cutoff,
                                             target_universe_snapshot_id="u-e2e")["snapshots"]
    stage = compute_theme_stage(history, as_of=day)
    persist_theme_stage_snapshot("demo_domain", target, "Fixture", stage,
                                 score_version="theme_mainline_dynamic_v3", universe_snapshot_id="u-e2e")
    opportunity = next(item for item in list_chain_opportunities("demo_domain", as_of=day,
                        analysis_cutoff=cutoff)["opportunities"] if item["node_id"] == target)
    persist_chain_opportunity_snapshot("demo_domain", opportunity, universe_snapshot_id="u-e2e")
    signal = batch_snapshots._snapshot_one("demo_domain", target, persist_stock_scores=False,
        persist_trade_signals=True, persist_theme_score=False, **kwargs)
    assert signal["trade_signal_count"] == 1, signal
    assert signal["trade_signal_failed_count"] == 0, signal
    conn = get_conn()
    try:
        assert conn.execute("SELECT snapshot_date FROM trade_signal_snapshot_v2").fetchone()[0] == day
    finally:
        conn.close()
    # The clock/calendar and financial facts are fixture boundaries, not live-market acceptance.
    brief = build_daily_research_brief(trade_date=day, domain_id="demo_domain", as_of=cutoff,
                                      universe_snapshot_id="u-e2e")["data"]
    assert brief["analysis_cutoff"] == cutoff
    assert brief["domain"]["theme_count"] == brief["domain"]["opportunity_count"] == brief["domain"]["signal_count"] == 1
    assert sum(len(item["relations"]) for item in brief["domain"]["text_impact"]["objects"]) > 0
    assert brief["domain"]["top_themes"][0]["quality"]["config_hash"] == config_hash
    assert brief["writes_performed"] is False
