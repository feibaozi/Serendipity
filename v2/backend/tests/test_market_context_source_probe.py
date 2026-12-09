from pathlib import Path
import time

from fastapi.testclient import TestClient

from app.data_history import market_context_source_probe as probe
from app.data_history.trade_calendar import upsert_trade_calendar_records
from app.db import connection
from app.db.connection import get_conn
from app.main import app


def _use_temp_db(monkeypatch, tmp_path: Path) -> None:
    monkeypatch.setattr(connection, "get_v2_db_path", lambda: tmp_path / "source_probe.db")


def _calendar() -> None:
    upsert_trade_calendar_records(
        [
            {"trade_date": "2026-08-03", "is_open": 1},
            {"trade_date": "2026-08-04", "is_open": 1},
            {"trade_date": "2026-08-05", "is_open": 1},
        ],
        source_id="calendar/test",
    )


def _fake_result(candidate, dates, symbols, sectors):
    return {
        "candidate_id": candidate["candidate_id"],
        "category": candidate["category"],
        "provider": candidate["provider"],
        "endpoint": candidate["endpoint"],
        "label": candidate["label"],
        "status": "passed",
        "read_only": True,
        "writes_performed": False,
        "requested_date_count": len(dates),
        "requested_dates": dates,
        "requested_symbol_count": len(symbols),
        "requested_sector_count": len(sectors),
        "successful_call_count": 1,
        "failed_call_count": 0,
        "row_count": 2,
        "observed_date_count": len(dates),
        "request_coverage_pct": 100.0,
        "event_date_coverage_pct": 100.0,
        "observed_fields": candidate["required_fields"],
        "required_fields": candidate["required_fields"],
        "missing_required_fields": [],
        "latest_date": dates[-1],
        "errors": [],
        "samples": [],
        "capabilities": {"historical": True, "fact_write": False},
        "checked_at": "2026-08-11T00:00:00+00:00",
    }


def _table_counts() -> dict[str, int]:
    conn = get_conn()
    try:
        return {
            table: int(conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0])
            for table in ("market_breadth_daily_v2", "sector_daily_v2", "stock_daily_v2")
        }
    finally:
        conn.close()


def test_source_probe_job_is_traceable_and_does_not_write_facts(monkeypatch, tmp_path):
    _use_temp_db(monkeypatch, tmp_path)
    _calendar()
    monkeypatch.setitem(probe._PROBE_HANDLERS, "tushare/daily", _fake_result)
    client = TestClient(app)
    before = _table_counts()

    created = client.post(
        "/api/v2/history/quality/market-context/source-probes",
        json={
            "start_date": "2026-08-03",
            "end_date": "2026-08-05",
            "candidate_ids": ["tushare/daily"],
            "symbols": ["000001"],
        },
    )

    assert created.status_code == 200
    assert created.json()["ok"] is True
    job_id = created.json()["data"]["job_id"]
    detail = client.get(f"/api/v2/history/quality/market-context/source-probes/{job_id}").json()
    after = _table_counts()

    assert detail["data"]["status"] == "succeeded"
    assert detail["data"]["summary"]["read_only"] is True
    assert detail["data"]["summary"]["writes_performed"] is False
    assert detail["data"]["summary"]["results"][0]["status"] == "passed"
    assert before == after


def test_source_probe_rejects_active_duplicate_and_supports_read_only_rerun(monkeypatch, tmp_path):
    _use_temp_db(monkeypatch, tmp_path)
    _calendar()
    monkeypatch.setitem(probe._PROBE_HANDLERS, "tushare/daily", _fake_result)
    client = TestClient(app)
    created = probe.create_market_context_source_probe_job(
        start_date="2026-08-03",
        end_date="2026-08-05",
        candidate_ids=["tushare/daily"],
        symbols=["000001"],
    )
    # A queued job blocks a duplicate request before it is executed.
    duplicate = client.post(
        "/api/v2/history/quality/market-context/source-probes",
        json={
            "start_date": "2026-08-03",
            "end_date": "2026-08-05",
            "candidate_ids": ["tushare/daily"],
        },
    )
    assert duplicate.json()["ok"] is False
    assert "active" in duplicate.json()["error"]

    probe.execute_market_context_source_probe_job(created["job_id"])
    rerun = client.post(f"/api/v2/history/quality/market-context/source-probes/{created['job_id']}/run")
    assert rerun.status_code == 200
    rerun_detail = client.get(f"/api/v2/history/quality/market-context/source-probes/{created['job_id']}").json()["data"]
    assert rerun_detail["status"] == "succeeded"
    assert rerun_detail["summary"]["writes_performed"] is False


def test_source_probe_handler_timeout_is_recorded_without_blocking_job(monkeypatch, tmp_path):
    _use_temp_db(monkeypatch, tmp_path)
    _calendar()

    def hanging_handler(candidate, dates, symbols, sectors):
        time.sleep(0.2)
        return _fake_result(candidate, dates, symbols, sectors)

    monkeypatch.setitem(probe._PROBE_HANDLERS, "tushare/daily", hanging_handler)
    monkeypatch.setattr(probe, "SOURCE_HANDLER_TIMEOUT_SECONDS", 0.02)

    created = probe.create_market_context_source_probe_job(
        start_date="2026-08-03",
        end_date="2026-08-05",
        candidate_ids=["tushare/daily"],
        symbols=["000001"],
    )
    started = time.perf_counter()
    result = probe.execute_market_context_source_probe_job(created["job_id"])
    elapsed = time.perf_counter() - started

    assert result is not None
    # The handler sleeps for 0.2s. Allow Windows/SQLite scheduling overhead,
    # while still proving the caller does not wait for the full handler.
    assert elapsed < 0.35
    assert result["status"] == "failed"
    assert result["processed_probe_count"] == 1
    assert result["active_candidate_id"] is None
    assert result["summary"]["results"][0]["errors"][0]["type"] == "source_timeout"
    assert result["summary"]["writes_performed"] is False


def test_source_probe_persists_active_candidate_while_handler_runs(monkeypatch, tmp_path):
    _use_temp_db(monkeypatch, tmp_path)
    _calendar()
    entered = False

    def slow_handler(candidate, dates, symbols, sectors):
        nonlocal entered
        entered = True
        time.sleep(0.03)
        return _fake_result(candidate, dates, symbols, sectors)

    monkeypatch.setitem(probe._PROBE_HANDLERS, "tushare/daily", slow_handler)
    monkeypatch.setattr(probe, "SOURCE_HANDLER_TIMEOUT_SECONDS", 0.5)
    created = probe.create_market_context_source_probe_job(
        start_date="2026-08-03",
        end_date="2026-08-05",
        candidate_ids=["tushare/daily"],
        symbols=["000001"],
    )

    import threading

    worker = threading.Thread(target=probe.execute_market_context_source_probe_job, args=(created["job_id"],))
    worker.start()
    for _ in range(20):
        current = probe.get_market_context_source_probe_job(created["job_id"])
        if entered and current and current["active_candidate_id"] == "tushare/daily":
            break
        time.sleep(0.005)
    worker.join(timeout=1)

    assert entered is True
    assert current is not None
    assert current["active_candidate_label"] == "Tushare 个股日线"
    assert probe.get_market_context_source_probe_job(created["job_id"])["active_candidate_id"] is None


def test_source_probe_candidate_catalog_is_explicit(monkeypatch, tmp_path):
    _use_temp_db(monkeypatch, tmp_path)
    client = TestClient(app)
    response = client.get("/api/v2/history/quality/market-context/source-probes/candidates")
    assert response.status_code == 200
    candidates = response.json()["data"]["candidates"]
    assert {item["candidate_id"] for item in candidates} >= {
        "tushare/limit_list_d",
        "akshare_eastmoney/stock_zt_pool_zbgc_em",
        "akshare_eastmoney/stock_board_concept_hist_em",
        "akshare_eastmoney/stock_board_industry_hist_em",
        "tushare/ths_daily",
        "tushare/daily",
        "akshare_eastmoney/stock_zh_a_hist",
    }


def test_tushare_sector_probe_requires_full_date_coverage(monkeypatch):
    dates = ["2026-08-03", "2026-08-04", "2026-08-05"]

    class Frame:
        empty = False
        columns = ["ts_code", "trade_date", "pct_change"]

        def __init__(self, rows):
            self._rows = rows

        def to_dict(self, orient):
            assert orient == "records"
            return self._rows

    def fake_query(endpoint, *, params, fields):
        if endpoint == "ths_index":
            return Frame([{"ts_code": "883300.TI"}, {"ts_code": "883301.TI"}])
        return Frame([
            {"ts_code": code, "trade_date": params["trade_date"], "pct_change": 1.0}
            for code in ("883300.TI", "883301.TI")
        ])

    monkeypatch.setattr(probe, "query_tushare_df", fake_query)
    candidate = next(item for item in probe.available_probe_candidates() if item["candidate_id"] == "tushare/ths_daily")
    result = probe._probe_tushare_sector_daily(candidate, dates, [], ["半导体"])

    assert result["status"] == "passed"
    assert result["field_capabilities"]["amount"]["status"] == "not_provided_by_source"
    assert result["capability_warnings"][0]["field"] == "amount"
    assert result["request_strategy"] == "single_trade_date_all_sector_codes_parallel"
    assert result["request_unit_count"] == 3
    assert result["request_parallelism"] == 3
    assert result["request_windows"] == [
        {"start_date": "2026-08-03", "end_date": "2026-08-03", "trade_date_count": 1},
        {"start_date": "2026-08-04", "end_date": "2026-08-04", "trade_date_count": 1},
        {"start_date": "2026-08-05", "end_date": "2026-08-05", "trade_date_count": 1},
    ]
    assert result["sector_date_coverage"] == {"883300.TI": 100.0, "883301.TI": 100.0}
    assert result["missing_dates_by_sector"] == {"883300.TI": [], "883301.TI": []}


def test_cross_source_report_separates_value_mismatch_from_sector_coverage_only():
    dates = ["2026-08-03", "2026-08-04"]
    report = probe._build_cross_source_report(
        [
            {
                "candidate_id": "tushare/limit_list_d",
                "category": "broken_board",
                "provider": "tushare",
                "status": "passed",
                "comparison": {"date_counts": {"2026-08-03": 2, "2026-08-04": 3}, "observations": []},
            },
            {
                "candidate_id": "akshare_eastmoney/stock_zt_pool_zbgc_em",
                "category": "broken_board",
                "provider": "akshare_eastmoney",
                "status": "passed",
                "comparison": {"date_counts": {"2026-08-03": 2, "2026-08-04": 4}, "observations": []},
            },
            {
                "candidate_id": "tushare/daily",
                "category": "watch_quotes",
                "provider": "tushare",
                "status": "passed",
                "comparison": {
                    "date_counts": {"2026-08-03": 1, "2026-08-04": 1},
                    "observations": [
                        {"key": "000001|2026-08-03", "identity": "000001", "trade_date": "2026-08-03", "open": 10.0, "close": 10.5},
                    ],
                },
            },
            {
                "candidate_id": "akshare_eastmoney/stock_zh_a_hist",
                "category": "watch_quotes",
                "provider": "akshare_eastmoney",
                "status": "passed",
                "comparison": {
                    "date_counts": {"2026-08-03": 1, "2026-08-04": 1},
                    "observations": [
                        {"key": "000001|2026-08-03", "identity": "000001", "trade_date": "2026-08-03", "open": 10.0, "close": 10.5},
                    ],
                },
            },
            {
                "candidate_id": "tushare/ths_daily",
                "category": "sector_daily",
                "provider": "tushare",
                "status": "passed",
                "comparison": {"date_counts": {"2026-08-03": 2, "2026-08-04": 2}, "observations": []},
            },
            {
                "candidate_id": "akshare_eastmoney/stock_board_concept_hist_em",
                "category": "sector_daily",
                "provider": "akshare_eastmoney",
                "status": "passed",
                "comparison": {"date_counts": {"2026-08-03": 1, "2026-08-04": 1}, "observations": []},
            },
        ],
        dates,
    )

    by_category = {item["category"]: item for item in report["categories"]}
    assert by_category["broken_board"]["status"] == "warning"
    assert by_category["broken_board"]["mismatch_count"] == 1
    assert by_category["watch_quotes"]["status"] == "passed"
    assert by_category["watch_quotes"]["common_pair_count"] == 1
    assert by_category["sector_daily"]["status"] == "coverage_only"
    assert by_category["sector_daily"]["comparability_status"] == "coverage_only"


def test_cross_source_report_exposes_network_blocker_when_second_quote_source_fails():
    report = probe._build_cross_source_report(
        [
            {
                "candidate_id": "tushare/daily",
                "category": "watch_quotes",
                "provider": "tushare",
                "status": "passed",
                "errors": [],
                "comparison": {
                    "date_counts": {"2026-08-04": 1},
                    "observations": [
                        {"key": "000001|2026-08-04", "identity": "000001", "trade_date": "2026-08-04", "open": 10.0, "close": 10.5},
                    ],
                },
            },
            {
                "candidate_id": "akshare_eastmoney/stock_zh_a_hist",
                "category": "watch_quotes",
                "provider": "akshare_eastmoney",
                "status": "failed",
                "errors": [{"type": "SSLError", "message": "DECRYPTION_FAILED_OR_BAD_RECORD_MAC"}],
                "comparison": {"date_counts": {}, "observations": []},
            },
        ],
        ["2026-08-04"],
    )

    category = report["categories"][0]
    assert category["status"] == "network_blocked"
    assert category["comparability_status"] == "not_comparable"
    assert category["operational_status"] == "ready_with_warnings"
    assert category["usable_source_ids"] == ["tushare/daily"]
    assert category["source_blockers"][0]["failure_kind"] == "network_blocked"


def test_cross_source_report_allows_single_usable_source_for_operational_readiness():
    report = probe._build_cross_source_report(
        [
            {
                "candidate_id": "tushare/ths_daily",
                "category": "sector_daily",
                "provider": "tushare",
                "status": "passed",
                "errors": [],
                "comparison": {"date_counts": {"2026-08-04": 3}, "observations": []},
            },
            {
                "candidate_id": "akshare_eastmoney/stock_board_concept_hist_em",
                "category": "sector_daily",
                "provider": "akshare_eastmoney",
                "status": "failed",
                "errors": [{"type": "SSLError", "message": "network TLS blocked"}],
                "comparison": {"date_counts": {}, "observations": []},
            },
        ],
        ["2026-08-04"],
    )

    category = report["categories"][0]
    assert report["status"] == "ready_with_warnings"
    assert category["operational_status"] == "ready_with_warnings"
    assert category["single_source_allowed"] is True
    assert category["usable_source_ids"] == ["tushare/ths_daily"]
