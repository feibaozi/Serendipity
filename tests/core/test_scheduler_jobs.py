from core.scheduler.jobs import _refresh_governance_registry


def test_refresh_governance_registry_keeps_domain_order():
    def fake_refresh(domain_id, *, anchor_date, auto_report, lookback_days):
        return {
            "themes": {"inserted": len(domain_id)},
            "chain_candidates": {"inserted": 0},
            "stock_candidates": {"inserted": 0},
        }

    results = _refresh_governance_registry(
        ["solar_pv", "minor_metals_all"],
        "2026-07-05",
        lookback_days=5,
        refresh_fn=fake_refresh,
        worker_count=2,
    )

    assert [item["domain_id"] for item in results] == ["solar_pv", "minor_metals_all"]
    assert all(item["status"] == "success" for item in results)
    assert results[0]["payload"]["themes"]["inserted"] == len("solar_pv")


def test_refresh_governance_registry_collects_failures():
    def fake_refresh(domain_id, *, anchor_date, auto_report, lookback_days):
        if domain_id == "broken_domain":
            raise RuntimeError("boom")
        return {"themes": {}, "chain_candidates": {}, "stock_candidates": {}}

    results = _refresh_governance_registry(
        ["ok_domain", "broken_domain"],
        "2026-07-05",
        refresh_fn=fake_refresh,
        worker_count=2,
    )

    assert results[0]["domain_id"] == "ok_domain"
    assert results[0]["status"] == "success"
    assert results[1]["domain_id"] == "broken_domain"
    assert results[1]["status"] == "failed"
    assert "boom" in results[1]["error"]


def test_refresh_governance_registry_preserves_artifact_summary_payload():
    def fake_refresh(domain_id, *, anchor_date, auto_report, lookback_days):
        return {
            "themes": {"inserted": 1},
            "chain_candidates": {"inserted": 2},
            "stock_candidates": {"inserted": 3},
            "artifact_summary": {
                "official": {"themes": 1},
                "candidate": {"themes": 2, "chain_nodes": 2, "stocks": 3},
                "followups": {"pending": 1},
            },
        }

    results = _refresh_governance_registry(["solar_pv"], "2026-07-05", refresh_fn=fake_refresh, worker_count=1)

    assert results[0]["payload"]["artifact_summary"]["candidate"]["stocks"] == 3


def test_record_governance_refresh_runs_persists_artifact_summary(tmp_path, monkeypatch):
    from db import connection
    from core.scheduler.jobs import _record_governance_refresh_runs

    db_path = tmp_path / "serendipity.db"
    monkeypatch.setattr(connection, "get_db_path", lambda: str(db_path))
    connection.init_db()

    results = [
        {
            "domain_id": "solar_pv",
            "status": "success",
            "payload": {
                "themes": {"total_runtime_themes": 12},
                "report": {"status": "pending"},
                "artifact_summary": {
                    "official": {"themes": 3},
                    "candidate": {"themes": 4, "chain_nodes": 2, "stocks": 5},
                    "followups": {"pending": 1},
                    "runtime": {
                        "theme_registry_inserts": 2,
                        "theme_registry_updates": 7,
                        "chain_candidate_inserts": 1,
                        "stock_candidate_inserts": 3,
                    },
                },
            },
        },
        {
            "domain_id": "minor_metals_all",
            "status": "failed",
            "error": "boom",
        },
    ]

    persisted = _record_governance_refresh_runs("2026-07-10", results)

    assert persisted[0]["official_theme_count"] == 3
    assert persisted[0]["pending_stock_candidates"] == 5
    conn = connection.get_conn()
    try:
        rows = conn.execute(
            "SELECT domain_id, status, official_theme_count, pending_stock_candidates, error_text FROM governance_refresh_run ORDER BY domain_id"
        ).fetchall()
    finally:
        conn.close()

    assert [dict(row) for row in rows] == [
        {
            "domain_id": "minor_metals_all",
            "status": "failed",
            "official_theme_count": 0,
            "pending_stock_candidates": 0,
            "error_text": "boom",
        },
        {
            "domain_id": "solar_pv",
            "status": "success",
            "official_theme_count": 3,
            "pending_stock_candidates": 5,
            "error_text": "",
        },
    ]



def test_morning_brief_runs_for_all_active_domains(monkeypatch):
    from datetime import date

    from core.scheduler import jobs

    monkeypatch.setattr(jobs, "_get_active_domains", lambda: ["solar_pv", "minor_metals_all"])

    call_log = []

    class FakePipeline:
        def get_dashboard_data(self, domain_id, d):
            call_log.append(("dashboard", domain_id, d))
            return {
                "data_status": "ready",
                "hot_themes": [{"theme_name": "Alpha"}],
                "anomaly_alerts": [{"severity": "medium"}],
                "international_signals": [{"source_ticker": "NVDA"}],
                "catalyst_today": [{"title": "Event"}],
            }

    class FakeRouter:
        def run_batch(self, tasks):
            results = []
            for task in tasks:
                call_log.append(("task", task.domain_id, task.metadata.get("surface")))
                results.append({"status": "success", "content": "brief", "model": "demo-model", "domain_id": task.domain_id})
            return results

    class FakeTask:
        def __init__(self, task_type, domain_id, messages, metadata=None):
            self.task_type = task_type
            self.domain_id = domain_id
            self.messages = messages
            self.metadata = metadata or {}

    monkeypatch.setattr("core.pipeline.get_pipeline", lambda: FakePipeline())
    monkeypatch.setattr("core.llm.task_router.get_task_router", lambda: FakeRouter())
    monkeypatch.setattr("core.llm.task_router.LLMTask", FakeTask)

    jobs.morning_brief(date(2026, 7, 11))

    assert call_log == [
        ("dashboard", "solar_pv", date(2026, 7, 11)),
        ("dashboard", "minor_metals_all", date(2026, 7, 11)),
        ("task", "solar_pv", "scheduler_morning_brief"),
        ("task", "minor_metals_all", "scheduler_morning_brief"),
    ]



def test_us_market_close_scan_combines_domain_tickers_and_index_rules(tmp_path, monkeypatch):
    import sys
    from datetime import date as real_date
    from types import SimpleNamespace

    import pandas as pd

    from db import connection
    from core.scheduler import jobs

    db_path = tmp_path / "serendipity.db"
    monkeypatch.setattr(connection, "get_db_path", lambda: str(db_path))
    connection.init_db()

    class FakeDate:
        @staticmethod
        def today():
            return real_date(2026, 7, 11)

    monkeypatch.setattr(jobs, "date", FakeDate)
    monkeypatch.setattr(
        jobs,
        "_collect_domain_international_signal_rules",
        lambda: {
            "FSLR": {"domains": ["solar_pv"], "themes": ["\u5149\u4f0f\u7ec4\u4ef6"]},
            "NVDA": {"domains": ["ai_hardware"], "themes": ["AI\u670d\u52a1\u5668"]},
        },
    )
    monkeypatch.setattr(
        jobs,
        "_fetch_us_ticker_change_map_with_attempts",
        lambda tickers, as_of: (
            {
                "FSLR": {"change_pct": 3.5, "price": 210.0, "source": "unit"},
                "NVDA": {"change_pct": 1.2, "price": 130.0, "source": "unit"},
            },
            [{"source": "unit", "ticker": "FSLR", "status": "success"}],
        ),
    )
    monkeypatch.setitem(
        sys.modules,
        "akshare",
        SimpleNamespace(
            index_global_spot_em=lambda: pd.DataFrame(
                {
                    "\u540d\u79f0": ["\u8d39\u57ce\u534a\u5bfc\u4f53", "\u6807\u666e500"],
                    "\u6700\u65b0\u4ef7": [5200.0, 5600.0],
                    "\u6da8\u8dcc\u5e45": [2.4, 0.5],
                }
            )
        ),
    )

    result = jobs.us_market_close_scan()

    conn = connection.get_conn()
    try:
        rows = [dict(row) for row in conn.execute(
            "SELECT source_ticker, signal_type, mapped_domains, mapped_themes, narrative FROM international_signal ORDER BY source_ticker"
        ).fetchall()]
    finally:
        conn.close()

    assert result["rows_written"] == 2
    assert any(item["source"] == "unit" for item in result["attempts"])
    assert any(item["source"] == "akshare_global_index" for item in result["attempts"])
    assert [row["source_ticker"] for row in rows] == ["FSLR", "SOX"]
    assert rows[0]["signal_type"] == "us_stock_move"
    assert "solar_pv" in rows[0]["mapped_domains"]
    assert "\u5149\u4f0f\u7ec4\u4ef6" in rows[0]["mapped_themes"]
    assert rows[1]["signal_type"] == "us_index_move"
    assert "ai_hardware" in rows[1]["mapped_domains"]
    assert "AI\u82af\u7247" in rows[1]["mapped_themes"]


def test_get_active_domains_falls_back_to_loaded_domains(monkeypatch):
    from types import SimpleNamespace

    from core.scheduler import jobs

    monkeypatch.setattr("yaml.safe_load", lambda *_args, **_kwargs: {})
    monkeypatch.setattr(
        "core.domain.domain_loader.get_domain_loader",
        lambda: SimpleNamespace(load_all=lambda: {"solar_pv": object(), "minor_metals_all": object()}),
    )

    active = jobs._get_active_domains()

    assert active == ["solar_pv", "minor_metals_all"]


def test_scheduler_lists_stock_quality_gate():
    from core.scheduler import jobs

    listed = jobs.list_all_jobs()

    assert any(item["id"] == "stock_quality_gate" and item["func"] == "daily_stock_quality_gate" for item in listed)


def test_daily_stock_quality_gate_uses_active_domains(monkeypatch):
    from core.scheduler import jobs

    calls = []
    monkeypatch.setattr(jobs, "_get_active_domains", lambda: ["solar_pv", "ai_hardware"])

    def fake_repair(domain_ids, *, market_days, score_days, only_when_needed):
        calls.append((domain_ids, market_days, score_days, only_when_needed))
        return {"ok": True, "repaired_count": 1, "skipped_count": 1, "domains": []}

    monkeypatch.setattr("core.stock.data_quality_repair.repair_domains_stock_data", fake_repair)
    monkeypatch.setattr(jobs, "_record_stock_quality_gate_run", lambda run_date, result: {"run_date": run_date, "status": "success"})

    result = jobs.daily_stock_quality_gate()

    assert result["ok"] is True
    assert result["run_log"]["status"] == "success"
    assert calls == [(["solar_pv", "ai_hardware"], 30, 30, True)]


def test_record_stock_quality_gate_run_persists_summary(tmp_path, monkeypatch):
    from db import connection
    from core.scheduler import jobs

    db_path = tmp_path / "serendipity.db"
    monkeypatch.setattr(connection, "get_db_path", lambda: str(db_path))
    connection.init_db()

    row = jobs._record_stock_quality_gate_run(
        "2026-07-17",
        {
            "ok": True,
            "repaired_count": 1,
            "skipped_count": 2,
            "domains": [
                {"domain_id": "solar_pv", "ok": True},
                {"domain_id": "ai_hardware", "ok": True, "skipped": True},
                {"domain_id": "minor_metals_all", "ok": True, "skipped": True},
            ],
        },
    )

    assert row["status"] == "success"
    assert row["domain_count"] == 3
    conn = connection.get_conn()
    try:
        saved = dict(conn.execute("SELECT run_date, status, repaired_count, skipped_count, error_count FROM stock_quality_gate_run").fetchone())
    finally:
        conn.close()

    assert saved == {
        "run_date": "2026-07-17",
        "status": "success",
        "repaired_count": 1,
        "skipped_count": 2,
        "error_count": 0,
    }


def test_fetch_us_ticker_change_map_falls_back_to_stooq(monkeypatch):
    import sys
    from datetime import date as real_date
    from types import SimpleNamespace

    import pandas as pd

    from core.scheduler import jobs

    class FakeYFinanceFetcher:
        def fetch_us_stock(self, ticker, start, end):
            raise RuntimeError("rate limited")

    monkeypatch.setitem(
        sys.modules,
        "data.fetchers.yfinance_fetcher",
        SimpleNamespace(YFinanceFetcher=FakeYFinanceFetcher),
    )
    monkeypatch.setattr(
        jobs,
        "_fetch_eastmoney_global_ticker_change_map",
        lambda tickers, as_of: ({}, [{"source": "eastmoney_global", "ticker": "FSLR", "status": "empty"}]),
    )
    monkeypatch.setattr(
        jobs,
        "_fetch_stooq_ticker_change",
        lambda ticker, as_of: {"change_pct": 4.0, "price": 10.4, "source": "stooq", "ticker": ticker, "source_date": "2026-07-10"},
    )

    moves, attempts = jobs._fetch_us_ticker_change_map_with_attempts(["FSLR"], real_date(2026, 7, 11))

    assert moves["FSLR"]["source"] == "stooq"
    assert any(item["source"] == "yfinance" and item["status"] == "failed" for item in attempts)
    assert any(item["source"] == "stooq" and item["status"] == "success" for item in attempts)




def test_fetch_us_ticker_change_map_uses_eastmoney_before_stooq(monkeypatch):
    import sys
    from datetime import date as real_date
    from types import SimpleNamespace

    from core.scheduler import jobs

    class FakeYFinanceFetcher:
        def fetch_us_stock(self, ticker, start, end):
            raise RuntimeError("rate limited")

    monkeypatch.setitem(
        sys.modules,
        "data.fetchers.yfinance_fetcher",
        SimpleNamespace(YFinanceFetcher=FakeYFinanceFetcher),
    )
    monkeypatch.setattr(
        jobs,
        "_fetch_eastmoney_global_ticker_change_map",
        lambda tickers, as_of: (
            {"NVDA": {"change_pct": 3.1, "price": 195.0, "source": "eastmoney_global", "ticker": "NVDA", "source_date": "2026-07-11"}},
            [{"source": "eastmoney_global", "ticker": "NVDA", "status": "success"}],
        ),
    )
    monkeypatch.setattr(
        jobs,
        "_fetch_stooq_ticker_change",
        lambda ticker, as_of: (_ for _ in ()).throw(AssertionError("stooq should not run when eastmoney succeeds")),
    )

    moves, attempts = jobs._fetch_us_ticker_change_map_with_attempts(["NVDA"], real_date(2026, 7, 11))

    assert moves["NVDA"]["source"] == "eastmoney_global"
    assert any(item["source"] == "eastmoney_global" and item["status"] == "success" for item in attempts)
