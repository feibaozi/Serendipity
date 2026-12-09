from app.themes import batch_snapshots


def test_theme_snapshot_batch_is_bounded_and_collects_failures(monkeypatch):
    cutoffs = []
    monkeypatch.setattr(
        batch_snapshots,
        "list_domains",
        lambda: [{"domain_id": "solar_pv"}, {"domain_id": "chips"}],
    )
    monkeypatch.setattr(
        batch_snapshots,
        "list_domain_themes",
        lambda domain_id, stock_limit=5: {
            "data": {
                "themes": [
                    {"theme_id": f"{domain_id}-theme-1"},
                    {"theme_id": f"{domain_id}-theme-2"},
                ]
            }
        },
    )
    def fake_snapshot(domain_id, theme_id, **kwargs):
        cutoffs.append(kwargs["analysis_cutoff"])
        return {
            "domain_id": domain_id,
            "theme_id": theme_id,
            "status": "failed" if theme_id.endswith("2") else "succeeded",
            "trade_signal_results": [] if theme_id.endswith("2") else [{"status": "succeeded", "action_label": "track"}],
        }
    monkeypatch.setattr(batch_snapshots, "_snapshot_one", fake_snapshot)

    result = batch_snapshots.run_theme_score_snapshot_batch(
        themes_per_domain=2,
        max_workers=1,
    )

    assert result["candidate_count"] == 4
    assert result["succeeded_count"] == 2
    assert result["failed_count"] == 2
    assert result["status"] == "partial"
    assert result["action_label_counts"] == {"track": 2}
    assert len(set(cutoffs)) == 1


def _evaluation_fixture(code, boundary=False):
    from app.scoring.context import StockEvaluationContext
    context = StockEvaluationContext(code, "fact", "stock_fact_rule_v2", "2026-08-28T23:59:59+08:00", "2026-08-28", "uv-test")
    score = {"total_score": None if boundary else 70, "score_version": context.score_version,
             "evaluation_context": context.to_dict(), "quality_status": "individual_boundary" if boundary else "partial",
             "input_status": "individual_boundary" if boundary else "ready", "factors": [{"factor_id": "test"}]}
    from dataclasses import replace
    fit = replace(context, score_kind="research_fit", score_version="stock_alpha_rule_v1", domain_id="demo", chain_node_id="theme", config_hash="fixture")
    return {"ok": True, "data": {"context": context.to_dict(), "profile": {"symbol": code},
        "fact_score": score, "research_fit": {**score, "score_version": fit.score_version, "evaluation_context": fit.to_dict()},
        "signal": None if boundary else {"total_score": 58, "action_label": "track", "quality_status": "partial"},
        "quality": {"status": "individual_boundary" if boundary else "partial"}}}


def test_analysis_snapshot_reuses_unified_evaluation_and_full_context(monkeypatch):
    calls = []
    monkeypatch.setattr(batch_snapshots, "evaluate_stock", lambda code, **kw: calls.append(kw) or _evaluation_fixture(code))
    def detail(**kwargs):
        kwargs["score_reader"]("000831")
        return {"ok": True, "data": {"theme": {"stocks": [{"stock_code": "000831"}], "mainline_score": {"total_score": 70}}}}
    monkeypatch.setattr(batch_snapshots, "get_theme_detail", detail)
    monkeypatch.setattr(batch_snapshots, "persist_theme_score_snapshot", lambda **_: {"snapshot_id": "theme", "total_score": 70})
    saved_contexts = []
    monkeypatch.setattr(batch_snapshots, "persist_stock_score_evidence", lambda *args, context: {"score_record_key": context.record_key})
    monkeypatch.setattr(batch_snapshots, "persist_stock_score_snapshot", lambda *args, context, **kw: saved_contexts.append(context) or {"snapshot_id": context.record_key})
    monkeypatch.setattr(batch_snapshots, "persist_trade_signal_snapshot", lambda *args, **kw: {"snapshot_id": "signal"})
    result = batch_snapshots._snapshot_one("demo", "theme", persist_stock_scores=True, fact_date="2026-08-28")
    assert len(calls) == 1
    assert {context.score_kind for context in saved_contexts} == {"fact", "research_fit"}
    assert result["stock_count"] == result["alpha_stock_count"] == result["trade_signal_count"] == 1


def test_analysis_snapshot_excludes_financial_boundary_from_scores_and_signal(monkeypatch):
    monkeypatch.setattr(batch_snapshots, "get_theme_detail", lambda **kw: {"ok": True, "data": {
        "theme": {"stocks": [{"stock_code": "002731"}], "mainline_score": {"total_score": 70}}}})
    monkeypatch.setattr(batch_snapshots, "evaluate_stock", lambda code, **kw: _evaluation_fixture(code, True))
    monkeypatch.setattr(batch_snapshots, "persist_theme_score_snapshot", lambda **_: {"snapshot_id": "theme", "total_score": 70})
    monkeypatch.setattr(batch_snapshots, "persist_stock_score_snapshot", lambda *args, **kw: (_ for _ in ()).throw(AssertionError("boundary must not persist")))
    monkeypatch.setattr(batch_snapshots, "persist_trade_signal_snapshot", lambda *args, **kw: (_ for _ in ()).throw(AssertionError("boundary must not persist")))
    result = batch_snapshots._snapshot_one("demo", "theme", persist_stock_scores=True, fact_date="2026-08-28")
    assert result["stock_excluded_count"] == result["alpha_stock_excluded_count"] == result["trade_signal_excluded_count"] == 1


def test_scoped_analysis_excludes_non_tradable_mapped_stocks(monkeypatch, tmp_path):
    from app.db import connection

    monkeypatch.setattr(connection, "get_v2_db_path", lambda: tmp_path / "scoped-analysis.db")
    connection.init_db()
    conn = connection.get_conn()
    try:
        conn.execute(
            """
            INSERT INTO market_universe_snapshot_v2
            (snapshot_id, rule_id, rule_version, market, as_of_date, built_at,
             status, quality_status, state_quality_status)
            VALUES ('scope-1', 'BACKTEST_A', 'v1', 'A_SHARE', '2026-09-10',
                    '2026-09-10T16:00:00+00:00', 'completed', 'verified', 'verified')
            """
        )
        conn.execute(
            """
            INSERT INTO market_universe_member_v2
            (snapshot_id, entity_id, stock_code, canonical_name, is_included, is_tradable,
             eligibility_status, quality_status, state_quality_status)
            VALUES ('scope-1', 'e-1', '000001', '可交易', 1, 1,
                    'eligible', 'verified', 'verified')
            """
        )
        conn.commit()
    finally:
        conn.close()

    assert batch_snapshots._tradable_codes_for_scope(
        ["000001", "000996"], "scope-1"
    ) == {"000001"}


def test_trade_signal_batch_is_separate_from_theme_persistence(monkeypatch):
    captured = {}

    def fake_theme_batch(**kwargs):
        captured.update(kwargs)
        return {"status": "succeeded"}

    monkeypatch.setattr(batch_snapshots, "run_theme_score_snapshot_batch", fake_theme_batch)

    result = batch_snapshots.run_trade_signal_snapshot_batch(
        domain_ids=["solar_pv"],
        themes_per_domain=4,
        max_workers=1,
        stock_limit=8,
        universe_snapshot_id="uv-1",
    )

    assert result["status"] == "succeeded"
    assert captured == {
        "domain_ids": ["solar_pv"],
        "themes_per_domain": 4,
        "max_workers": 1,
        "stock_limit": 8,
        "persist_stock_scores": False,
        "persist_trade_signals": True,
        "persist_theme_score": False,
        "universe_snapshot_id": "uv-1",
        "analysis_cutoff": None,
    }


def test_trade_signal_batch_does_not_inherit_alpha_partial_status(monkeypatch):
    monkeypatch.setattr(
        batch_snapshots,
        "run_theme_score_snapshot_batch",
        lambda **_: {
            "status": "partial",
            "trade_signal_snapshot_partial_count": 0,
            "trade_signal_snapshot_failed_count": 0,
            "results": [{
                "status": "succeeded",
                "alpha_stock_partial_count": 3,
                "trade_signal_count": 3,
            }],
        },
    )

    result = batch_snapshots.run_trade_signal_snapshot_batch(domain_ids=["demo"])

    assert result["status"] == "succeeded"
