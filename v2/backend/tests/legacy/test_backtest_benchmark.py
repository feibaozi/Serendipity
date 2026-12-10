from __future__ import annotations

from pathlib import Path

from app.backtests.benchmark import (
    get_benchmark_coverage,
    list_benchmark_daily_records,
    normalize_benchmark_code,
    upsert_benchmark_daily_records,
)
from app.data_history.trade_calendar import upsert_trade_calendar_records
from app.db import connection
from app.db.connection import init_db


def _use_temp_db(monkeypatch, tmp_path: Path) -> None:
    monkeypatch.setattr(connection, "get_v2_db_path", lambda: tmp_path / "benchmark.db")
    init_db()


def test_benchmark_code_and_records_are_normalized(monkeypatch, tmp_path):
    _use_temp_db(monkeypatch, tmp_path)
    assert normalize_benchmark_code("000300.CSI") == "000300.CSI"
    result = upsert_benchmark_daily_records(
        [
            {"ts_code": "000300.SH", "trade_date": "20260803", "close": "4100.2"},
            {"trade_date": "bad", "close": 1},
        ],
        source_id="fake/index_daily",
        quality_status="passed",
    )
    assert result["written_count"] == 1
    assert result["skipped_count"] == 1
    records = list_benchmark_daily_records("000300.SH")
    assert records[0]["benchmark_code"] == "000300.SH"
    assert records[0]["trade_date"] == "2026-08-03"
    assert records[0]["close"] == 4100.2


def test_benchmark_coverage_blocks_missing_and_low_quality_dates(monkeypatch, tmp_path):
    _use_temp_db(monkeypatch, tmp_path)
    upsert_trade_calendar_records(
        [
            {"trade_date": "2026-08-03", "is_open": 1},
            {"trade_date": "2026-08-04", "is_open": 1},
            {"trade_date": "2026-08-05", "is_open": 0},
        ],
        source_id="fake/calendar",
        market="CN_A_SHARE",
        quality_status="passed",
    )
    upsert_benchmark_daily_records(
        [
            {"trade_date": "2026-08-03", "close": 100.0},
            {"trade_date": "2026-08-04", "close": 101.0},
        ],
        benchmark_code="000300.SH",
        source_id="fake/index_daily",
        quality_status="warning",
    )
    blocked = get_benchmark_coverage(
        start_date="2026-08-03",
        end_date="2026-08-04",
    )
    assert blocked["status"] == "blocked"
    assert blocked["strict_ready"] is False
    assert blocked["missing_dates"] == ["2026-08-03", "2026-08-04"]
    assert blocked["coverage_pct"] == 0.0

    upsert_benchmark_daily_records(
        [{"trade_date": "2026-08-03", "close": 100.0}, {"trade_date": "2026-08-04", "close": 101.0}],
        benchmark_code="000300.SH",
        source_id="fake/index_daily_verified",
        quality_status="verified",
    )
    ready = get_benchmark_coverage(
        start_date="2026-08-03",
        end_date="2026-08-04",
    )
    assert ready["status"] == "ready"
    assert ready["strict_ready"] is True
    assert ready["observed_date_count"] == 2
    assert ready["missing_dates"] == []
    assert ready["coverage_pct"] == 100.0


def test_benchmark_coverage_requires_calendar(monkeypatch, tmp_path):
    _use_temp_db(monkeypatch, tmp_path)
    upsert_benchmark_daily_records(
        [{"trade_date": "2026-08-03", "close": 100.0}],
        benchmark_code="000300.SH",
        source_id="fake/index_daily",
        quality_status="passed",
    )
    result = get_benchmark_coverage(
        start_date="2026-08-03",
        end_date="2026-08-03",
    )
    assert result["status"] == "blocked"
    assert result["reason"] == "calendar_has_no_open_dates"


def test_benchmark_refresh_persists_relay_source_and_exact_date(monkeypatch, tmp_path):
    import pandas as pd
    from app.backtests import benchmark
    _use_temp_db(monkeypatch, tmp_path)
    calls = []
    def read(endpoint, **kwargs):
        calls.append((endpoint, kwargs))
        frame = pd.DataFrame([{'ts_code': '000300.SH', 'trade_date': '20261023', 'close': 4100, 'pct_chg': 1}])
        frame.attrs.update(source_id='tushare_relay/index_daily', pagination_complete=True)
        return frame
    monkeypatch.setattr(benchmark, 'query_quant_df', read)
    result = benchmark.refresh_benchmark_daily(start_date='2026-10-23', end_date='2026-10-23')
    assert result['ok']
    assert calls[0][0] == 'index_daily'
    rows = list_benchmark_daily_records('000300.SH')
    assert len(rows) == 1 and rows[0]['source_id'] == 'tushare_relay/index_daily'
    assert rows[0]['trade_date'] == '2026-10-23'


def test_benchmark_refresh_rejects_wrong_date_without_writing(monkeypatch, tmp_path):
    import pandas as pd
    from app.backtests import benchmark
    _use_temp_db(monkeypatch, tmp_path)
    monkeypatch.setattr(benchmark, 'query_quant_df', lambda *a, **kw: pd.DataFrame([
        {'ts_code': '000300.SH', 'trade_date': '20261022', 'close': 4100, 'pct_chg': 1},
    ]))
    result = benchmark.refresh_benchmark_daily(start_date='2026-10-23', end_date='2026-10-23')
    assert result['ok'] is False
    assert not list_benchmark_daily_records('000300.SH')
