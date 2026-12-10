from pathlib import Path
import pandas as pd
import pytest

from fastapi.testclient import TestClient

from app.data_history.trade_calendar import upsert_trade_calendar_records
from app.data_history.stock_basic import upsert_stock_basic_records
from app.data_history.stock_daily import upsert_stock_daily_records
from app.db import connection
from app.main import app
from app.market_universe import daily_update
from app.market_universe.service import build_universe_snapshot, refresh_stock_master
from app.market_universe.state import upsert_stock_master_history_records


def _use_temp_db(monkeypatch, tmp_path: Path) -> None:
    monkeypatch.setattr(connection, "get_v2_db_path", lambda: tmp_path / "daily-update.db")


def _seed_open_date() -> None:
    upsert_trade_calendar_records(
        [{"trade_date": "20260807", "is_open": 1}],
        source_id="fake/trade_cal",
        quality_status="passed",
    )


def _state_result(*, quality: str = "verified") -> dict:
    return {
        "job_id": "state-job-1",
        "status": "succeeded",
        "success_date_count": 1,
        "strict_date_count": 1 if quality == "verified" else 0,
        "partial_date_count": 0 if quality == "verified" else 1,
        "failed_date_count": 0,
        "summary": {
            "overall_quality_status": quality,
            "date_results": [
                {
                    "as_of_date": "2026-08-07",
                    "snapshots": [
                        {"rule_id": "BACKTEST_A", "snapshot_id": "uv2-daily-test"}
                    ],
                }
            ],
            "failed_dates": [],
        },
    }


def test_daily_update_successfully_orchestrates_all_stages(monkeypatch, tmp_path):
    _use_temp_db(monkeypatch, tmp_path)
    _seed_open_date()
    monkeypatch.setattr(
        daily_update,
        "query_quant_df",
        lambda *args, **kw: pd.DataFrame([
                    {
                        "ts_code": "000001.SZ",
                        "name": "One Bank",
                        "exchange": "SZSE",
                        "market": "Main",
                        "list_status": "L",
                        "list_date": "20200101",
                    }
                ] if kw["params"]["list_status"] == "L" else []),
    )
    monkeypatch.setattr(daily_update, "create_state_backfill_job", lambda **_: {"job_id": "state-job-1"})
    monkeypatch.setattr(daily_update, "execute_state_backfill_job", lambda _, **kw: _state_result())
    monkeypatch.setattr(
        daily_update,
        "materialize_daily_price_snapshot",
        lambda **kwargs: {
            "as_of_date": kwargs["as_of_date"],
            "quality_status": "passed",
            "source_error": None,
            "write": {"written_count": 1},
        },
    )

    job = daily_update.create_daily_update_job(
        as_of_date="2026-08-07",
        dry_run=False,
    )
    result = daily_update.execute_daily_update_job(job["job_id"])

    assert result["status"] == "succeeded"
    assert result["as_of_date"] == "2026-08-07"
    assert result["snapshot_id"] == "uv2-daily-test"
    assert result["state_job_id"] == "state-job-1"
    assert result["summary"]["quality_status"] == "verified"
    assert result["summary"]["stages"]["daily_price"]["quality_status"] == "passed"


def test_refresh_basic_never_rewrites_cache_on_source_failure(monkeypatch):
    def failed(*args, **kwargs):
        raise RuntimeError("source unavailable")
    monkeypatch.setattr(daily_update, "query_quant_df", failed)
    monkeypatch.setattr(daily_update, "upsert_stock_basic_records", lambda *a, **kw: pytest.fail("must not write"))
    with pytest.raises(RuntimeError, match="source unavailable"):
        daily_update._refresh_basic(source_run_id="failed-basic-test")


def test_listing_refresh_stages_all_statuses_before_write(monkeypatch):
    def read(*args, **kwargs):
        if kwargs["params"]["list_status"] == "D":
            raise RuntimeError("D unavailable")
        return pd.DataFrame([{"ts_code": "000001.SZ", "list_status": "L"}])
    monkeypatch.setattr(daily_update, "query_quant_df", read)
    monkeypatch.setattr(daily_update, "upsert_stock_basic_records", lambda *a, **kw: pytest.fail("partial write"))
    with pytest.raises(RuntimeError, match="D unavailable"):
        daily_update._refresh_basic(source_run_id="test")


def _seed_reconciliation_stocks(monkeypatch, tmp_path):
    _use_temp_db(monkeypatch, tmp_path)
    upsert_stock_basic_records([
        {"ts_code": f"00000{i}.SZ", "name": f"Stock {i}", "exchange": "SZSE",
         "market": "Main", "list_status": "D" if i == 4 else "L",
         "list_date": "20200101", "delist_date": "20260801" if i == 4 else None}
        for i in range(1, 7)
    ], source_id="fake/basic", quality_status="passed")
    refresh_stock_master(source_run_id="test")


def test_targeted_review_skips_full_halt_and_delisted_but_checks_intraday(monkeypatch, tmp_path):
    _seed_reconciliation_stocks(monkeypatch, tmp_path)
    calls = []
    def read(endpoint, params, fields):
        calls.append(params["ts_code"])
        return [{"ts_code": params["ts_code"], "trade_date": "20260807", "close": 10}]
    monkeypatch.setattr(daily_update, "_default_reader", read)
    rows, report = daily_update._reconcile_daily_rows(
        [{"ts_code": "000001.SZ", "trade_date": "20260807"}],
        target="2026-08-07", market="A_SHARE",
        reader=lambda *a: [
            {"ts_code": "000002.SZ", "trade_date": "20260807", "suspend_type": "S"},
            {"ts_code": "000003.SZ", "trade_date": "20260807", "suspend_type": "S", "suspend_timing": "09:30-10:30"},
        ],
    )
    assert calls == ["000003.SZ", "000005.SZ", "000006.SZ"]
    assert report["suspended"] == ["000002.SZ"]
    assert report["not_applicable"] == ["000004.SZ"]
    assert len(rows) == 4


def test_targeted_review_stops_on_channel_failure_and_preserves_unknown(monkeypatch, tmp_path):
    from app.data_sources.tushare_relay_client import TushareRelayError
    _seed_reconciliation_stocks(monkeypatch, tmp_path)
    def failed(*args):
        raise TushareRelayError("limited", kind="rate_limit", retry_after=60)
    monkeypatch.setattr(daily_update, "_default_reader", failed)
    rows, report = daily_update._reconcile_daily_rows(
        [{"ts_code": "000001.SZ", "trade_date": "20260807"}],
        target="2026-08-07", market="A_SHARE", reader=lambda *a: [],
    )
    assert report["requested"] == report["unresolved"] == ["000002.SZ"]
    assert report["errors"][0]["retry_after"] == 60
    assert report["deferred"] == ["000003.SZ", "000005.SZ", "000006.SZ"]
    assert len(rows) == 1


def test_empty_bulk_does_not_trigger_stock_scan(monkeypatch):
    with pytest.raises(ValueError, match="empty"):
        daily_update._reconcile_daily_rows([], target="2026-08-07", market="A_SHARE", reader=lambda *a: pytest.fail("unexpected read"))


def test_real_daily_flow_reuses_quote_without_requesting_name_history(monkeypatch, tmp_path):
    _use_temp_db(monkeypatch, tmp_path)
    _seed_open_date()
    upsert_stock_basic_records([
        {"ts_code": "000001.SZ", "name": "Bank", "exchange": "SZSE", "market": "Main",
         "list_status": "L", "list_date": "20200101"},
    ], source_id="fake/basic", quality_status="passed")
    refresh_stock_master(source_run_id="test")
    calls = []
    def read(endpoint, params, fields):
        calls.append((endpoint, params))
        if endpoint == "daily":
            return [{"ts_code": "000001.SZ", "trade_date": "20260807", "open": 10, "high": 11,
                     "low": 9, "close": 10, "pre_close": 10, "pct_chg": 0, "vol": 100, "amount": 100}]
        return []
    monkeypatch.setattr(daily_update, "_default_reader", read)
    job = daily_update.create_daily_update_job(as_of_date="2026-08-07", dry_run=False, refresh_basic=False)
    result = daily_update.execute_daily_update_job(job["job_id"])
    assert sum(endpoint == "daily" for endpoint, _ in calls) == 1
    assert sum(endpoint == "suspend_d" for endpoint, _ in calls) == 1
    assert not any(endpoint == "namechange" for endpoint, _ in calls)
    assert result["summary"]["stages"]["daily_price"]["quality_status"] == "passed"
    assert result["status"] == "succeeded"
    report = daily_update.get_daily_update_quality(as_of_date="2026-08-07")
    assert report["history_state"]["verified_count"] == 1


def test_quality_uses_preferred_state_across_sources(monkeypatch, tmp_path):
    _use_temp_db(monkeypatch, tmp_path)
    upsert_stock_basic_records([
        {"ts_code": "000001.SZ", "name": "Bank", "exchange": "SZSE", "market": "Main",
         "list_status": "L", "list_date": "20200101"},
    ], source_id="fake/basic", quality_status="passed")
    refresh_stock_master(source_run_id="test")
    row = {"stock_code": "000001", "entity_id": "stock:000001.SZ", "as_of_date": "2026-08-07",
           "canonical_name": "Bank", "list_status": "L", "list_date": "2020-01-01", "is_st": 0, "is_suspended": 0}
    upsert_stock_master_history_records([row], source_id="old/verified", quality_status="verified")
    upsert_stock_master_history_records([row], source_id=daily_update.SOURCE_ID, quality_status="partial")
    report = daily_update.get_daily_update_quality(as_of_date="2026-08-07")
    assert report["history_state"]["row_count"] == 1
    assert report["history_state"]["verified_count"] == 1


def test_daily_update_keeps_partial_quality_visible(monkeypatch, tmp_path):
    _use_temp_db(monkeypatch, tmp_path)
    _seed_open_date()
    monkeypatch.setattr(daily_update, "create_state_backfill_job", lambda **_: {"job_id": "state-job-2"})
    monkeypatch.setattr(
        daily_update,
        "execute_state_backfill_job",
        lambda _, **kw: _state_result(quality="partial"),
    )
    monkeypatch.setattr(
        daily_update,
        "materialize_daily_price_snapshot",
        lambda **_: {"quality_status": "partial", "source_error": None},
    )

    job = daily_update.create_daily_update_job(
        as_of_date="2026-08-07",
        dry_run=True,
        refresh_basic=False,
    )
    result = daily_update.execute_daily_update_job(job["job_id"])

    assert result["status"] == "partial"
    assert result["summary"]["quality_status"] == "partial"
    assert result["summary"]["stages"]["history_state"]["quality_status"] == "partial"


def test_daily_update_skips_closed_date_without_source_request(monkeypatch, tmp_path):
    _use_temp_db(monkeypatch, tmp_path)
    upsert_trade_calendar_records(
        [{"trade_date": "20260808", "is_open": 0}],
        source_id="fake/trade_cal",
        quality_status="passed",
    )
    refresh_called = []
    monkeypatch.setattr(daily_update, "refresh_trade_calendar", lambda **_: refresh_called.append(True))

    job = daily_update.create_daily_update_job(
        as_of_date="2026-08-08",
        refresh_calendar=False,
    )
    result = daily_update.execute_daily_update_job(job["job_id"])

    assert result["status"] == "skipped_no_trade"
    assert result["summary"]["target_resolution"]["calendar_status"] == "closed"
    assert refresh_called == []


def test_daily_update_list_recovers_orphaned_queued_job(monkeypatch, tmp_path):
    _use_temp_db(monkeypatch, tmp_path)
    _seed_open_date()
    job = daily_update.create_daily_update_job(
        as_of_date="2026-08-07",
        refresh_basic=False,
    )
    conn = connection.get_conn()
    try:
        conn.execute(
            "UPDATE market_universe_daily_update_job_v2 SET requested_at=? WHERE job_id=?",
            ("2020-01-01T00:00:00+00:00", job["job_id"]),
        )
        conn.commit()
    finally:
        conn.close()

    rows = daily_update.list_daily_update_jobs()

    recovered = next(item for item in rows if item["job_id"] == job["job_id"])
    assert recovered["status"] == "failed"
    assert recovered["started_at"] is None
    assert recovered["finished_at"]
    assert recovered["summary"]["recovery"]["reason"] == "stale_queued_job"
    assert "可点击重试" in recovered["error_message"]


def test_daily_update_retry_batch_can_queue_different_dates(monkeypatch, tmp_path):
    _use_temp_db(monkeypatch, tmp_path)
    first = daily_update.create_daily_update_job(as_of_date="2026-08-05")
    second = daily_update.create_daily_update_job(
        as_of_date="2026-08-06",
        allow_queue=True,
    )

    assert first["status"] == "queued"
    assert second["status"] == "queued"
    assert first["job_id"] != second["job_id"]


def test_daily_update_api_is_registered_and_maps_request_fields(monkeypatch, tmp_path):
    _use_temp_db(monkeypatch, tmp_path)
    captured = {}

    def fake_create(**kwargs):
        captured.update(kwargs)
        return {"job_id": "daily-api-job", "status": "queued"}

    monkeypatch.setattr("app.api.market_universe.create_daily_update_job", fake_create)
    monkeypatch.setattr("app.api.market_universe.execute_daily_update_job", lambda _: None)
    client = TestClient(app)

    response = client.post(
        "/api/v2/universe/daily-update/jobs",
        json={
            "as_of_date": "2026-08-07",
            "dry_run": True,
            "refresh_trade_calendar": False,
            "refresh_stock_basic": False,
        },
    )

    assert response.status_code == 200
    assert response.json()["data"]["job_id"] == "daily-api-job"
    assert captured["refresh_calendar"] is False
    assert captured["refresh_basic"] is False
    schema = client.get("/openapi.json").json()
    assert "/api/v2/universe/daily-update/jobs" in schema["paths"]
    assert "/api/v2/universe/daily-update/jobs/{job_id}/resume" in schema["paths"]


@pytest.mark.parametrize('quote_source', ['tushare/daily', 'datahubco/daily', 'tushare_relay/daily', 'tushare_proxy/daily', 'tushare_official/daily'])
def test_daily_update_quality_report_distinguishes_strict_daily_coverage(monkeypatch, tmp_path, quote_source):
    _use_temp_db(monkeypatch, tmp_path)
    _seed_open_date()
    upsert_stock_basic_records(
        [{
            "ts_code": "000001.SZ",
            "name": "One Bank",
            "exchange": "SZSE",
            "market": "Main",
            "list_status": "L",
            "list_date": "20200101",
        }],
        source_id="fake/stock_basic",
        quality_status="passed",
    )
    refresh_stock_master(source_run_id="daily-quality-test")
    upsert_stock_master_history_records(
        [{
            "stock_code": "000001",
            "entity_id": "stock:000001.SZ",
            "as_of_date": "2026-08-07",
            "canonical_name": "One Bank",
            "list_status": "L",
            "is_st": 0,
            "is_suspended": 0,
            "list_date": "2020-01-01",
            "delist_date": None,
        }],
        source_id=daily_update.SOURCE_ID,
        source_run_id="daily-quality-test",
        quality_status="verified",
    )
    snapshot = build_universe_snapshot(
        rule_id="BACKTEST_A",
        market="A_SHARE",
        as_of_date="2026-08-07",
        source_run_id="daily-quality-test",
    )
    upsert_stock_daily_records(
        [{"stock_code": "000001", "trade_date": "2026-08-07", "close": 10}],
        source_id=quote_source,
        quality_status="passed",
    )

    report = daily_update.get_daily_update_quality(as_of_date="2026-08-07")

    assert report["strict_ready"] is True
    assert report["quality_status"] == "passed"
    assert report["history_state"]["verified_count"] == 1
    assert report["daily_price"]["coverage_pct"] == 100.0
    assert report["universe_snapshot"]["snapshot_id"] == snapshot["snapshot_id"]


def test_daily_update_quality_api_exposes_read_only_report(monkeypatch, tmp_path):
    _use_temp_db(monkeypatch, tmp_path)
    expected = {
        "market": "A_SHARE",
        "as_of_date": "2026-08-07",
        "quality_status": "partial",
        "strict_ready": False,
        "blocking_reasons": ["daily_price_missing"],
    }
    monkeypatch.setattr(
        "app.api.market_universe.get_daily_update_quality",
        lambda **_: expected,
    )

    response = TestClient(app).get(
        "/api/v2/universe/daily-update/quality",
        params={"as_of_date": "2026-08-07"},
    )

    assert response.status_code == 200
    assert response.json()["data"] == expected


def test_daily_update_quality_uses_tradable_snapshot_scope_for_prices(monkeypatch, tmp_path):
    _use_temp_db(monkeypatch, tmp_path)
    _seed_open_date()
    upsert_stock_basic_records(
        [
            {
                "ts_code": "000001.SZ",
                "name": "One Bank",
                "exchange": "SZSE",
                "market": "Main",
                "list_status": "L",
                "list_date": "20200101",
            },
            {
                "ts_code": "000002.SZ",
                "name": "Two Bank",
                "exchange": "SZSE",
                "market": "Main",
                "list_status": "L",
                "list_date": "20200101",
            },
        ],
        source_id="fake/stock_basic",
        quality_status="passed",
    )
    refresh_stock_master(source_run_id="daily-quality-scope-test")
    upsert_stock_master_history_records(
        [
            {
                "stock_code": "000001",
                "entity_id": "stock:000001.SZ",
                "as_of_date": "2026-08-07",
                "canonical_name": "One Bank",
                "list_status": "L",
                "is_st": 0,
                "is_suspended": 0,
                "list_date": "2020-01-01",
                "delist_date": None,
            },
            {
                "stock_code": "000002",
                "entity_id": "stock:000002.SZ",
                "as_of_date": "2026-08-07",
                "canonical_name": "Two Bank",
                "list_status": "L",
                "is_st": 0,
                "is_suspended": 1,
                "list_date": "2020-01-01",
                "delist_date": None,
            },
        ],
        source_id=daily_update.SOURCE_ID,
        source_run_id="daily-quality-scope-test",
        quality_status="verified",
    )
    snapshot = build_universe_snapshot(
        rule_id="BACKTEST_A",
        market="A_SHARE",
        as_of_date="2026-08-07",
        source_run_id="daily-quality-scope-test",
    )
    upsert_stock_daily_records(
        [{"stock_code": "000001", "trade_date": "2026-08-07", "close": 10}],
        source_id="tushare/daily",
        quality_status="passed",
    )

    report = daily_update.get_daily_update_quality(as_of_date="2026-08-07")

    assert snapshot["member_count"] == 2
    assert report["strict_ready"] is True
    assert report["daily_price"]["expected_stock_count"] == 1
    assert report["daily_price"]["stock_count"] == 1
    assert report["daily_price"]["coverage_pct"] == 100.0
