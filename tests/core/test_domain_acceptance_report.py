from types import SimpleNamespace

from core.domain.acceptance_report import (
    build_domain_acceptance_report,
    load_domain_acceptance_report,
    run_acceptance_repair,
    save_domain_acceptance_report,
)


def _issue(severity="INFO", category="test", message="ok", detail="", code="OK"):
    return SimpleNamespace(severity=severity, category=category, message=message, detail=detail, code=code)


def _report(metrics=None, is_valid=True):
    return SimpleNamespace(
        is_valid=is_valid,
        display_name="测试领域",
        metrics=metrics or {},
        issues=[_issue()],
    )


def test_acceptance_report_builds_and_persists(monkeypatch, tmp_path):
    import core.domain.acceptance_report as module

    metrics = {
        "chain_count": 1,
        "chain_node_count": 31,
        "chain_ticker_count": 20,
        "theme_hot_score_rows": 30,
        "stock_five_dim_score_rows": 40,
        "bottleneck_ranking_rows": 12,
        "stock_daily_coverage_pct": 100.0,
        "financial_coverage_pct": 100.0,
        "stock_score_coverage_pct": 100.0,
    }
    monkeypatch.setattr(module, "validate_domain", lambda domain_id, include_data=True: _report(metrics))
    monkeypatch.setattr(
        module,
        "_safe_bootstrap_snapshot",
        lambda domain_id: {
            "metrics": metrics,
            "steps": {
                "graph": True,
                "stock_daily": True,
                "theme_hot": True,
                "financial_data": True,
                "stock_five_dim": True,
                "bottleneck_runtime": True,
            },
            "readiness": {"status": "operational", "label": "已就绪", "message": "ok"},
        },
    )

    report = build_domain_acceptance_report("demo")
    path = save_domain_acceptance_report(report, root=tmp_path)
    loaded = load_domain_acceptance_report("demo", root=tmp_path)

    assert report["status"] == "passed"
    assert path.exists()
    assert loaded["domain_id"] == "demo"
    assert loaded["checks"][0]["name"] == "领域配置可加载"


def test_acceptance_report_recommends_repair_actions(monkeypatch):
    import core.domain.acceptance_report as module

    metrics = {
        "chain_count": 1,
        "chain_node_count": 31,
        "chain_ticker_count": 20,
        "theme_hot_score_rows": 0,
        "stock_five_dim_score_rows": 0,
        "bottleneck_ranking_rows": 0,
        "stock_daily_coverage_pct": 0.0,
        "financial_coverage_pct": 0.0,
        "stock_score_coverage_pct": 0.0,
    }
    monkeypatch.setattr(module, "validate_domain", lambda domain_id, include_data=True: _report(metrics))
    monkeypatch.setattr(
        module,
        "_safe_bootstrap_snapshot",
        lambda domain_id: {
            "metrics": metrics,
            "steps": {
                "graph": False,
                "stock_daily": False,
                "theme_hot": False,
                "financial_data": False,
                "stock_five_dim": False,
                "bottleneck_runtime": False,
            },
            "readiness": {"status": "runtime_pending"},
        },
    )

    report = build_domain_acceptance_report("demo")

    assert report["status"] == "needs_repair"
    assert report["repair_actions"] == [
        "graph",
        "theme_hot",
        "stock_daily",
        "financial_data",
        "stock_five_dim",
        "bottleneck_runtime",
    ]


def test_run_acceptance_repair_runs_missing_actions(monkeypatch, tmp_path):
    import core.domain.acceptance_report as module
    import core.domain.bootstrap as bootstrap

    calls = []
    snapshots = [
        {
            "metrics": {"chain_count": 1, "chain_node_count": 31, "chain_ticker_count": 20},
            "steps": {"graph": False, "stock_daily": False, "theme_hot": False, "financial_data": False, "stock_five_dim": False, "bottleneck_runtime": False},
            "readiness": {"status": "runtime_pending"},
        },
        {
            "metrics": {
                "chain_count": 1,
                "chain_node_count": 31,
                "chain_ticker_count": 20,
                "theme_hot_score_rows": 30,
                "stock_five_dim_score_rows": 30,
                "bottleneck_ranking_rows": 20,
                "stock_daily_coverage_pct": 100.0,
                "financial_coverage_pct": 100.0,
                "stock_score_coverage_pct": 100.0,
            },
            "steps": {"graph": True, "stock_daily": True, "theme_hot": True, "financial_data": True, "stock_five_dim": True, "bottleneck_runtime": True},
            "readiness": {"status": "operational"},
        },
    ]

    monkeypatch.setattr(module, "validate_domain", lambda domain_id, include_data=True: _report(snapshots[-1]["metrics"]))
    monkeypatch.setattr(module, "_safe_bootstrap_snapshot", lambda domain_id: snapshots.pop(0) if snapshots else snapshots[-1])
    monkeypatch.setattr(module, "REPORT_ROOT", tmp_path)

    def fake_bootstrap(domain_id, actions, force=True):
        calls.append((domain_id, actions, force))
        return {"results": [{"action": action, "status": "success", "message": "ok"} for action in actions]}

    monkeypatch.setattr(bootstrap, "run_domain_bootstrap", fake_bootstrap)

    result = run_acceptance_repair("demo")

    assert calls
    assert calls[0][0] == "demo"
    assert "graph" in calls[0][1]
    assert result["report"]["path"]
