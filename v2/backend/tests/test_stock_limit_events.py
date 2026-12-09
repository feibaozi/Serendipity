from __future__ import annotations

from pathlib import Path

import pandas as pd
import pytest

from app.data_history.stock_limit_events import (
    fetch_limit_events,
    get_limit_fact_coverage,
    normalize_limit_type,
    persist_limit_events,
    get_broken_board_event_count,
)
from app.data_history.trade_calendar import upsert_trade_calendar_records
from app.db import connection


def _use_temp_db(monkeypatch, tmp_path: Path) -> None:
    monkeypatch.setattr(connection, "get_v2_db_path", lambda: tmp_path / "limit-events.db")


def test_limit_type_normalization_is_explicit():
    assert normalize_limit_type("U") == "limit_up"
    assert normalize_limit_type("D") == "limit_down"
    assert normalize_limit_type("Z") == "broken_board"
    assert normalize_limit_type("other") == "unknown"


@pytest.mark.parametrize('row', [
    {'ts_code':'000001.SZ','trade_date':'20260812','limit':'Z'},
    {'ts_code':'000001.SZ','trade_date':'20260813','limit':'unknown'},
])
def test_invalid_event_cannot_establish_complete_coverage(monkeypatch, tmp_path, row):
    _use_temp_db(monkeypatch,tmp_path)
    upsert_trade_calendar_records([{'trade_date':'2026-08-13','is_open':1}],source_id='test/calendar',quality_status='passed')
    monkeypatch.setattr('app.data_history.stock_limit_events.query_quant_df',lambda *a,**kw:pd.DataFrame([row]))
    result=fetch_limit_events('2026-08-13','2026-08-13')
    assert result['status']=='partial'
    persist_limit_events(result)
    coverage=get_limit_fact_coverage('2026-08-13','2026-08-13')
    assert coverage['status']!='passed'
    assert coverage['covered_date_count']==0
    assert get_broken_board_event_count('2026-08-13') is None


def test_limit_event_refresh_persists_zero_event_days_and_is_idempotent(monkeypatch, tmp_path):
    _use_temp_db(monkeypatch, tmp_path)
    upsert_trade_calendar_records(
        [
            {"trade_date": "2026-08-13", "is_open": 1},
            {"trade_date": "2026-08-14", "is_open": 1},
        ],
        source_id="test/calendar",
        quality_status="passed",
    )

    def fake_query(api_name, *, params=None, fields="", identity_fields=()):
        assert api_name == "limit_list_d"
        if params["trade_date"] == "20260813":
            return pd.DataFrame(
                [
                    {
                        "ts_code": "600001.SH",
                        "trade_date": "20260813",
                        "close": 10.0,
                        "pct_chg": 10.0,
                        "first_time": "093000",
                        "last_time": "150000",
                        "open_times": 0,
                        "up_stat": "1/1",
                        "limit": "U",
                    }
                ]
            )
        return pd.DataFrame()

    monkeypatch.setattr("app.data_history.stock_limit_events.query_quant_df", fake_query)
    result = fetch_limit_events("2026-08-13", "2026-08-14")
    assert result["status"] == "passed"
    assert result["row_count"] == 1
    assert result["successful_dates"] == ["2026-08-13", "2026-08-14"]

    first_write = persist_limit_events(result)
    second_write = persist_limit_events(result)
    assert first_write["written_event_count"] == 1
    assert second_write["written_event_count"] == 1

    coverage = get_limit_fact_coverage("2026-08-13", "2026-08-14")
    assert coverage["status"] == "passed"
    assert coverage["covered_date_count"] == 2
    assert coverage["event_count"] == 1
    assert coverage["missing_dates"] == []
    assert [row["row_count"] for row in coverage["rows"]] == [1, 0]


def test_limit_fact_coverage_distinguishes_missing_and_failed_dates(monkeypatch, tmp_path):
    _use_temp_db(monkeypatch, tmp_path)
    upsert_trade_calendar_records(
        [
            {"trade_date": "2026-08-13", "is_open": 1},
            {"trade_date": "2026-08-14", "is_open": 1},
        ],
        source_id="test/calendar",
        quality_status="passed",
    )
    result = {
        "source_id": "tushare_relay/limit_list_d",
        "expected_dates": ["2026-08-13", "2026-08-14"],
        "date_results": [
            {
                "trade_date": "2026-08-13",
                "status": "failed",
                "row_count": 0,
                "error_message": "permission",
            }
        ],
        "events": [],
        "status": "failed",
    }
    persist_limit_events(result)
    coverage = get_limit_fact_coverage("2026-08-13", "2026-08-14")
    assert coverage["status"] == "blocked"
    assert coverage["failed_dates"] == ["2026-08-13"]
    assert coverage["missing_dates"] == ["2026-08-14"]
