def test_run_domain_bootstrap_skips_ready_steps(monkeypatch):
    from core.domain import bootstrap

    snapshots = [
        {
            "report": object(),
            "readiness": {"status": "bootstrap_pending"},
            "metrics": {},
            "steps": {"graph": True, "theme_hot": False, "financial_data": False, "stock_five_dim": False, "bottleneck_runtime": False},
        },
        {
            "report": object(),
            "readiness": {"status": "runtime_pending"},
            "metrics": {},
            "steps": {"graph": True, "theme_hot": True, "financial_data": True, "stock_five_dim": True, "bottleneck_runtime": False},
        },
    ]
    monkeypatch.setattr(bootstrap, "get_domain_bootstrap_snapshot", lambda domain_id: snapshots.pop(0))

    calls = {"theme": [], "financial": [], "stock": []}

    def fake_theme_backfill(domain_id: str, days: int):
        calls["theme"].append((domain_id, days))

    def fake_stock_backfill(domain_id: str, days: int):
        calls["stock"].append((domain_id, days))
        return {"scored_rows": 12, "covered_stocks": 3, "pool_size": 4}

    def fake_financial_backfill(domain_id: str):
        calls["financial"].append(domain_id)
        return {"target_stocks": 5, "synced_codes": 4, "rows_inserted": 80, "financial_coverage_pct": 90.0, "financial_missing_ticker_count": 1}

    import scripts.backfill_theme_hot_score as theme_script
    import scripts.backfill_stock_five_dim as stock_script
    import scripts.backfill_domain_financial as financial_script

    monkeypatch.setattr(theme_script, "backfill", fake_theme_backfill)
    monkeypatch.setattr(stock_script, "backfill", fake_stock_backfill)
    monkeypatch.setattr(financial_script, "backfill", fake_financial_backfill)

    governance_calls = []

    def fake_refresh_domain_governance(domain_id: str, auto_report: bool = True):
        governance_calls.append((domain_id, auto_report))
        return {
            "artifact_summary": {
                "official": {"themes": 1},
                "candidate": {"themes": 2, "chain_nodes": 3, "stocks": 4},
                "followups": {"pending": 1},
            },
            "report": {"status": "pending"},
        }

    monkeypatch.setattr("core.domain.candidate_registry.refresh_domain_governance", fake_refresh_domain_governance)

    result = bootstrap.run_domain_bootstrap(
        "solar_pv",
        actions=["graph", "theme_hot", "financial_data", "stock_five_dim"],
        theme_days=20,
        stock_days=15,
    )

    assert result["ok"] is True
    assert result["results"][0]["status"] == "skipped"
    assert result["results"][0]["action"] == "graph"
    assert result["results"][-1]["action"] == "governance_refresh"
    assert result["results"][-1]["status"] == "success"
    assert result["results"][-1]["artifact_summary"]["candidate"]["stocks"] == 4
    assert governance_calls == [("solar_pv", True)]
    assert calls["theme"] == [("solar_pv", 20)]
    assert calls["financial"] == ["solar_pv"]
    assert calls["stock"] == [("solar_pv", 15)]


def test_run_domain_bootstrap_collects_errors(monkeypatch):
    from core.domain import bootstrap

    snapshots = [
        {
            "report": object(),
            "readiness": {"status": "missing_graph"},
            "metrics": {},
            "steps": {"graph": False, "theme_hot": False, "financial_data": False, "stock_five_dim": False, "bottleneck_runtime": False},
        },
        {
            "report": object(),
            "readiness": {"status": "missing_graph"},
            "metrics": {},
            "steps": {"graph": False, "theme_hot": False, "financial_data": False, "stock_five_dim": False, "bottleneck_runtime": False},
        },
    ]
    monkeypatch.setattr(bootstrap, "get_domain_bootstrap_snapshot", lambda domain_id: snapshots.pop(0))

    import scripts.backfill_graph_artifacts as graph_script

    def fake_backfill_domains(domain_ids: list[str]):
        raise RuntimeError("graph build failed")

    monkeypatch.setattr(graph_script, "backfill_domains", fake_backfill_domains)

    result = bootstrap.run_domain_bootstrap("minor_metals_all", actions=["graph"])

    assert result["ok"] is False
    assert result["results"][0]["status"] == "error"
    assert "graph build failed" in result["results"][0]["message"]



def test_run_domain_bootstrap_rejects_unknown_actions():
    from core.domain import bootstrap

    try:
        bootstrap.run_domain_bootstrap("solar_pv", actions=["graph", "unknown_action"])
    except ValueError as exc:
        assert "unknown_action" in str(exc)
    else:
        raise AssertionError("Expected ValueError for unsupported bootstrap action")



def test_run_domain_bootstrap_force_reruns_ready_steps(monkeypatch):
    from core.domain import bootstrap

    snapshots = [
        {
            "report": object(),
            "readiness": {"status": "operational"},
            "metrics": {},
            "steps": {"graph": True, "theme_hot": True, "financial_data": True, "stock_five_dim": True, "bottleneck_runtime": True},
        },
        {
            "report": object(),
            "readiness": {"status": "operational"},
            "metrics": {},
            "steps": {"graph": True, "theme_hot": True, "financial_data": True, "stock_five_dim": True, "bottleneck_runtime": True},
        },
    ]
    monkeypatch.setattr(bootstrap, "get_domain_bootstrap_snapshot", lambda domain_id: snapshots.pop(0))

    calls = {"theme": [], "stock": []}

    def fake_theme_backfill(domain_id: str, days: int):
        calls["theme"].append((domain_id, days))

    def fake_stock_backfill(domain_id: str, days: int):
        calls["stock"].append((domain_id, days))
        return {"scored_rows": 6, "covered_stocks": 2, "pool_size": 3}

    import scripts.backfill_theme_hot_score as theme_script
    import scripts.backfill_stock_five_dim as stock_script

    monkeypatch.setattr(theme_script, "backfill", fake_theme_backfill)
    monkeypatch.setattr(stock_script, "backfill", fake_stock_backfill)

    governance_calls = []

    def fake_refresh_domain_governance(domain_id: str, auto_report: bool = True):
        governance_calls.append((domain_id, auto_report))
        return {
            "artifact_summary": {
                "official": {"themes": 2},
                "candidate": {"themes": 1, "chain_nodes": 0, "stocks": 2},
                "followups": {"pending": 0},
            },
            "report": {"status": "pending"},
        }

    monkeypatch.setattr("core.domain.candidate_registry.refresh_domain_governance", fake_refresh_domain_governance)

    result = bootstrap.run_domain_bootstrap(
        "solar_pv",
        actions=["theme_hot", "stock_five_dim"],
        theme_days=10,
        stock_days=12,
        force=True,
    )

    assert result["ok"] is True
    assert [item["status"] for item in result["results"]] == ["success", "success", "success"]
    assert result["results"][-1]["action"] == "governance_refresh"
    assert governance_calls == [("solar_pv", True)]
    assert calls["theme"] == [("solar_pv", 10)]
    assert calls["stock"] == [("solar_pv", 12)]



def test_run_domain_bootstrap_marks_governance_refresh_error(monkeypatch):
    from core.domain import bootstrap

    snapshots = [
        {
            "report": object(),
            "readiness": {"status": "bootstrap_pending"},
            "metrics": {},
            "steps": {"graph": True, "theme_hot": False, "financial_data": False, "stock_five_dim": False, "bottleneck_runtime": False},
        },
        {
            "report": object(),
            "readiness": {"status": "runtime_pending"},
            "metrics": {},
            "steps": {"graph": True, "theme_hot": True, "financial_data": True, "stock_five_dim": False, "bottleneck_runtime": False},
        },
    ]
    monkeypatch.setattr(bootstrap, "get_domain_bootstrap_snapshot", lambda domain_id: snapshots.pop(0))

    import scripts.backfill_theme_hot_score as theme_script

    monkeypatch.setattr(theme_script, "backfill", lambda domain_id, days: None)
    monkeypatch.setattr(
        "core.domain.candidate_registry.refresh_domain_governance",
        lambda domain_id, auto_report=True: (_ for _ in ()).throw(RuntimeError("governance refresh failed")),
    )

    result = bootstrap.run_domain_bootstrap("solar_pv", actions=["theme_hot"], theme_days=5)

    assert result["ok"] is False
    assert result["results"][-1]["action"] == "governance_refresh"
    assert result["results"][-1]["status"] == "error"
    assert "governance refresh failed" in result["results"][-1]["message"]


def test_get_domain_bootstrap_snapshot_derives_step_flags(monkeypatch):
    from core.domain import bootstrap

    class Report:
        metrics = {
            "global_graph_exists": True,
            "subchains_exists": False,
            "theme_hot_score_rows": 3,
            "chain_ticker_count": 10,
            "financial_coverage_pct": 75.0,
            "stock_five_dim_score_rows": 0,
            "bottleneck_ranking_rows": 2,
        }

    monkeypatch.setattr(
        bootstrap,
        "_domain_metrics",
        lambda domain_id: {
            "report": Report(),
            "readiness": {"status": "runtime_pending"},
            "metrics": dict(Report.metrics),
        },
    )

    snapshot = bootstrap.get_domain_bootstrap_snapshot("demo")

    assert snapshot["steps"] == {
        "graph": False,
        "stock_daily": False,
        "theme_hot": True,
        "financial_data": False,
        "stock_five_dim": False,
        "bottleneck_runtime": True,
    }



def test_run_domain_bootstrap_executes_bottleneck_runtime(monkeypatch):
    from core.domain import bootstrap

    snapshots = [
        {
            "report": object(),
            "readiness": {"status": "runtime_pending"},
            "metrics": {},
            "steps": {"graph": True, "theme_hot": True, "stock_five_dim": True, "bottleneck_runtime": False},
        },
        {
            "report": object(),
            "readiness": {"status": "operational"},
            "metrics": {},
            "steps": {"graph": True, "theme_hot": True, "stock_five_dim": True, "bottleneck_runtime": True},
        },
    ]
    monkeypatch.setattr(bootstrap, "get_domain_bootstrap_snapshot", lambda domain_id: snapshots.pop(0))

    calls = []

    def fake_run_bottleneck_scoring(active_domains, ds=None):
        calls.append((active_domains, ds))
        return {"domains": {"solar_pv": {"scored_nodes": 16, "scored_chains": 1}}}

    monkeypatch.setattr("core.scheduler.jobs.run_bottleneck_scoring", fake_run_bottleneck_scoring)
    monkeypatch.setattr("core.domain.candidate_registry.refresh_domain_governance", lambda domain_id, auto_report=True: {"artifact_summary": {"official": {"themes": 1}, "candidate": {"themes": 0, "chain_nodes": 0, "stocks": 0}, "followups": {"pending": 0}}, "report": {"status": "pending"}})

    result = bootstrap.run_domain_bootstrap("solar_pv", actions=["bottleneck_runtime"], force=True)

    assert result["ok"] is True
    assert result["results"][0]["action"] == "bottleneck_runtime"
    assert result["results"][0]["scored_nodes"] == 16
    assert calls == [(["solar_pv"], None)]


def test_run_domain_bootstrap_executes_stock_daily(monkeypatch):
    from core.domain import bootstrap

    snapshots = [
        {
            "report": object(),
            "readiness": {"status": "bootstrap_pending"},
            "metrics": {},
            "steps": {"graph": True, "stock_daily": False, "theme_hot": True, "financial_data": True, "stock_five_dim": True, "bottleneck_runtime": True},
        },
        {
            "report": object(),
            "readiness": {"status": "operational"},
            "metrics": {},
            "steps": {"graph": True, "stock_daily": True, "theme_hot": True, "financial_data": True, "stock_five_dim": True, "bottleneck_runtime": True},
        },
    ]
    monkeypatch.setattr(bootstrap, "get_domain_bootstrap_snapshot", lambda domain_id: snapshots.pop(0))

    calls = []

    def fake_stock_daily_backfill(domains, days):
        calls.append((domains, days))
        return {"target_codes": 5, "synced_codes": 5, "covered_after": 5, "rows_inserted": 100, "missing_after": []}

    monkeypatch.setattr("scripts.backfill_stock_daily.backfill", fake_stock_daily_backfill)

    result = bootstrap.run_domain_bootstrap("solar_pv", actions=["stock_daily"], stock_days=10)

    assert result["ok"] is True
    assert result["results"][0]["action"] == "stock_daily"
    assert result["results"][0]["synced_codes"] == 5
    assert calls == [(["solar_pv"], 30)]
