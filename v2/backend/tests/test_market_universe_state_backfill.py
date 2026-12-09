from pathlib import Path

from app.db import connection
from app.market_universe.state import (
    list_stock_master_history,
    verify_stock_master_history_records,
)
from app.market_universe.state_backfill import (
    SOURCE_ID,
    _is_explicit_intraday_suspension,
    materialize_history_state,
)


def _use_temp_db(monkeypatch, tmp_path: Path) -> None:
    monkeypatch.setattr(connection, "get_v2_db_path", lambda: tmp_path / "state-backfill.db")


def test_delisting_effective_day_does_not_require_quote_or_suspension():
    result = materialize_history_state(
        as_of_date="20261023", history_window_start="20261023", history_window_end="20261023",
        master_rows=[{"stock_code": "000016", "ts_code": "000016.SZ", "canonical_name": "Former Stock",
                      "list_status": "D", "list_date": "19920327", "delist_date": "20261023"}],
        reader=lambda *args: [],
    )
    assert result["counts"]["listed_as_of_count"] == 0
    assert result["dry_run_records"][0]["raw_evidence"]["suspension_source"] == "not_listed_or_delisted"


def _reader(endpoint, params, fields):
    target = params.get("trade_date") or params.get("end_date")
    if endpoint == "namechange":
        return [
            {
                "ts_code": "000001.SZ",
                "name": "Old Bank",
                "start_date": "20200101",
                "end_date": "",
            }
        ]
    if endpoint == "suspend_d":
        assert params == {"start_date": "20250506", "end_date": "20250506"}
        return [
            {
                "ts_code": "000001.SZ",
                "trade_date": target,
                "suspend_type": "S",
            }
        ]
    if endpoint == "stock_st":
        return [
            {
                "ts_code": "000001.SZ",
                "name": "*ST Old Bank",
                "trade_date": target,
                "type": "ST",
            }
        ]
    if endpoint == "daily":
        return []
    raise AssertionError(endpoint)


def _intraday_reader(endpoint, params, fields):
    if endpoint == "suspend_d":
        return [
            {
                "ts_code": "000001.SZ",
                "trade_date": params["start_date"],
                "suspend_type": "S",
                "suspend_timing": "13:00-13:10",
            }
        ]
    if endpoint == "daily":
        return [
            {
                "ts_code": "000001.SZ",
                "trade_date": params["trade_date"],
                "close": 10.0,
            }
        ]
    return _reader(endpoint, params, fields)


def test_history_state_materialization_is_dry_run_by_default(monkeypatch, tmp_path):
    _use_temp_db(monkeypatch, tmp_path)
    result = materialize_history_state(
        as_of_date="20250506",
        master_rows=[
            {
                "stock_code": "000001",
                "ts_code": "000001.SZ",
                "canonical_name": "Current Bank",
                "list_status": "L",
                "list_date": "19910403",
            }
        ],
        reader=_reader,
    )

    assert result["write_requested"] is False
    assert result["write"] is None
    assert result["counts"]["namechange_interval_count"] == 1
    assert result["counts"]["suspended_count"] == 1
    assert result["counts"]["st_count"] == 1
    assert list_stock_master_history(limit=10) == []
    assert result["dry_run_records"][0]["canonical_name"] == "Old Bank"
    assert result["dry_run_records"][0]["is_suspended"] is True


def test_history_state_materialization_writes_partial_rows_explicitly(monkeypatch, tmp_path):
    _use_temp_db(monkeypatch, tmp_path)
    result = materialize_history_state(
        as_of_date="20250506",
        master_rows=[
            {
                "stock_code": "000001",
                "ts_code": "000001.SZ",
                "canonical_name": "Current Bank",
                "list_status": "L",
                "list_date": "19910403",
            }
        ],
        reader=_reader,
        write=True,
        source_run_id="test-materialization",
    )

    assert result["write"]["written_count"] == 1
    rows = list_stock_master_history(as_of_date="20250506", limit=10)
    assert len(rows) == 1
    assert rows[0]["quality_status"] == "partial"
    assert rows[0]["canonical_name"] == "Old Bank"


def test_name_source_failure_does_not_block_state_write_or_verification(monkeypatch, tmp_path):
    _use_temp_db(monkeypatch, tmp_path)
    calls = {"namechange": 0}

    def flaky_reader(endpoint, params, fields):
        if endpoint == "namechange":
            calls[endpoint] += 1
            if calls[endpoint] == 1:
                raise RuntimeError("temporary provider error")
        return _reader(endpoint, params, fields)

    result = materialize_history_state(
        as_of_date="20250506",
        master_rows=[
            {
                "stock_code": "000001",
                "ts_code": "000001.SZ",
                "canonical_name": "Current Bank",
                "list_status": "L",
                "list_date": "19910403",
            }
        ],
        reader=flaky_reader,
        write=True,
        source_run_id="name-display-only",
    )

    assert calls["namechange"] == 1
    assert result["source_errors"] == []
    assert result["display_name_source_error"]["endpoint"] == "namechange"
    assert result["display_name_source_error"]["attempts"] == 1
    verified = verify_stock_master_history_records(
        source_id=SOURCE_ID, source_run_id="name-display-only", write=True,
    )
    assert verified["strict_ready"] is True


def test_history_state_materialization_reuses_successful_source_responses_in_batch():
    calls = {}

    def counting_reader(endpoint, params, fields):
        calls[endpoint] = calls.get(endpoint, 0) + 1
        return _reader(endpoint, params, fields)

    source_cache = {}
    first = materialize_history_state(
        as_of_date="20250506",
        master_rows=[
            {
                "stock_code": "000001",
                "ts_code": "000001.SZ",
                "canonical_name": "Current Bank",
                "list_status": "L",
                "list_date": "19910403",
            }
        ],
        reader=counting_reader,
        source_cache=source_cache,
    )
    second = materialize_history_state(
        as_of_date="20250506",
        master_rows=[
            {
                "stock_code": "000001",
                "ts_code": "000001.SZ",
                "canonical_name": "Current Bank",
                "list_status": "L",
                "list_date": "19910403",
            }
        ],
        reader=counting_reader,
        source_cache=source_cache,
    )

    assert first["source_cache"] == {
        "enabled": True,
        "hits": 0,
        "misses": 4,
        "entry_count": 4,
    }
    assert second["source_cache"] == {
        "enabled": True,
        "hits": 4,
        "misses": 0,
        "entry_count": 4,
    }
    assert calls == {"namechange": 1, "suspend_d": 1, "stock_st": 1, "daily": 1}


def test_intraday_suspension_with_daily_quote_is_verified_as_daily_tradable(
    monkeypatch, tmp_path
):
    _use_temp_db(monkeypatch, tmp_path)
    result = materialize_history_state(
        as_of_date="20250506",
        master_rows=[
            {
                "stock_code": "000001",
                "ts_code": "000001.SZ",
                "canonical_name": "Current Bank",
                "list_status": "L",
                "list_date": "19910403",
            }
        ],
        reader=_intraday_reader,
        write=True,
        source_run_id="intraday-materialization",
    )

    assert result["counts"]["intraday_suspended_count"] == 1
    assert result["write"]["written_count"] == 1
    rows = list_stock_master_history(as_of_date="2025-05-06", limit=10)
    assert rows[0]["is_suspended"] == 0
    report = verify_stock_master_history_records(
        source_id=SOURCE_ID,
        source_run_id="intraday-materialization",
        write=True,
    )
    assert report["strict_ready"] is True
    assert report["verified_count"] == 1


def test_intraday_suspension_with_seconds_is_verified_as_daily_tradable(
    monkeypatch, tmp_path
):
    _use_temp_db(monkeypatch, tmp_path)

    def reader(endpoint, params, fields):
        if endpoint == "suspend_d":
            return [
                {
                    "ts_code": "000001.SZ",
                "trade_date": params["start_date"],
                    "suspend_type": "S",
                    "suspend_timing": "10:34:11-10:44:11,10:47:25-10:57:25",
                }
            ]
        return _intraday_reader(endpoint, params, fields)

    result = materialize_history_state(
        as_of_date="20250506",
        master_rows=[
            {
                "stock_code": "000001",
                "ts_code": "000001.SZ",
                "canonical_name": "Current Bank",
                "list_status": "L",
                "list_date": "19910403",
            }
        ],
        reader=reader,
        write=True,
        source_run_id="intraday-seconds-materialization",
    )

    assert result["counts"]["intraday_suspended_count"] == 1
    assert result["counts"]["suspension_conflict_count"] == 0
    rows = list_stock_master_history(as_of_date="2025-05-06", limit=10)
    assert rows[0]["is_suspended"] == 0


def test_zero_length_suspend_timing_is_not_intraday():
    assert _is_explicit_intraday_suspension("09:30-09:30") is False
    assert _is_explicit_intraday_suspension("09:30-10:00") is True


def test_same_day_suspend_resume_without_daily_is_verified_as_full_day_halt(
    monkeypatch, tmp_path
):
    _use_temp_db(monkeypatch, tmp_path)

    def reader(endpoint, params, fields):
        if endpoint == "suspend_d":
            return [
                {
                    "ts_code": "000001.SZ",
                    "trade_date": params["start_date"],
                    "suspend_type": "S",
                    "suspend_timing": "09:30-09:30",
                },
                {
                    "ts_code": "000001.SZ",
                    "trade_date": params["start_date"],
                    "suspend_type": "R",
                    "suspend_timing": "09:30-09:30",
                },
            ]
        return _reader(endpoint, params, fields)

    result = materialize_history_state(
        as_of_date="20250506",
        master_rows=[
            {
                "stock_code": "000001",
                "ts_code": "000001.SZ",
                "canonical_name": "Current Bank",
                "list_status": "L",
                "list_date": "19910403",
            }
        ],
        reader=reader,
        write=True,
        source_run_id="same-day-sr-materialization",
    )

    assert result["counts"]["suspended_count"] == 1
    rows = list_stock_master_history(as_of_date="2025-05-06", limit=10)
    assert rows[0]["is_suspended"] == 1
    report = verify_stock_master_history_records(
        source_id=SOURCE_ID,
        source_run_id="same-day-sr-materialization",
        write=True,
    )
    assert report["strict_ready"] is True


def test_bse_legacy_code_from_daily_source_resolves_pre_switch_state(monkeypatch, tmp_path):
    _use_temp_db(monkeypatch, tmp_path)

    def reader(endpoint, params, fields):
        if endpoint == "namechange":
            return [{"ts_code": "920961.BJ", "name": "创远信科", "start_date": "20200101"}]
        if endpoint == "suspend_d":
            return []
        if endpoint == "stock_st":
            return []
        if endpoint == "daily":
            return [{"ts_code": "831961.BJ", "trade_date": params["trade_date"], "close": 10.0}]
        raise AssertionError(endpoint)

    result = materialize_history_state(
        as_of_date="20250916",
        master_rows=[
            {
                "stock_code": "920961",
                "ts_code": "920961.BJ",
                "canonical_name": "创远信科",
                "exchange": "BSE",
                "list_status": "L",
                "list_date": "20200727",
            }
        ],
        reader=reader,
        write=True,
        source_run_id="bse-legacy-code-materialization",
    )

    assert result["counts"]["historical_code_alias_count"] == 1
    rows = list_stock_master_history(as_of_date="2025-09-16", limit=10)
    assert rows[0]["is_suspended"] == 0
    report = verify_stock_master_history_records(
        source_id=SOURCE_ID,
        source_run_id="bse-legacy-code-materialization",
        write=True,
    )
    assert report["strict_ready"] is True
