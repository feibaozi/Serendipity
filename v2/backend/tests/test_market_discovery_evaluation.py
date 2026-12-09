from __future__ import annotations

from pathlib import Path

from app.backtests.benchmark import upsert_benchmark_daily_records
from app.data_history.stock_daily import upsert_stock_daily_records
from app.data_history.trade_calendar import upsert_trade_calendar_records
from app.db import connection
from app.db.connection import get_conn, init_db
from app.market_discovery.evaluation import (
    _load_sector_members,
    _portfolio_drawdown,
    compare_historical_reverse_discovery,
    evaluate_historical_reverse_discovery,
)
from app.market_universe.sector_source_contract import CHOICE_SECTOR_SOURCE_ID
from app.market_discovery.snapshots import persist_sector_anomaly_snapshot


def _use_temp_db(monkeypatch, tmp_path: Path) -> None:
    monkeypatch.setattr(connection, "get_v2_db_path", lambda: tmp_path / "evaluation.db")
    init_db()


def _calendar() -> list[dict[str, object]]:
    return [{"trade_date": f"2026-08-{day:02d}", "is_open": 1} for day in range(1, 23)]


def _daily_rows(stock_code: str, multiplier: float) -> list[dict[str, object]]:
    return [
        {
            "trade_date": f"2026-08-{day:02d}",
            "stock_code": stock_code,
            "stock_name": f"测试股{stock_code}",
            "open": 10 * multiplier + day * multiplier,
            "close": 10 * multiplier + day * multiplier,
        }
        for day in range(2, 23)
    ]


def _insert_choice_members(rows: list[dict[str, object]]) -> None:
    conn = get_conn()
    try:
        conn.executemany(
            """
            INSERT INTO choice_sector_membership_v2
            (sector_id, sector_type, sector_code, stock_code, as_of_date, is_member,
             source_id, source_run_id, fetched_at, data_version, quality_status, raw_json)
            VALUES (?, ?, ?, ?, ?, 1, ?, 'test', ?, 'test', 'verified', '{}')
            """,
            [
                (
                    f"{item['sector_type']}:{item['sector_code']}",
                    item["sector_type"],
                    item["sector_code"],
                    item["stock_code"],
                    item["as_of_date"],
                    CHOICE_SECTOR_SOURCE_ID,
                    f"{item['as_of_date']}T15:00:00+00:00",
                )
                for item in rows
            ],
        )
        conn.commit()
    finally:
        conn.close()


def test_historical_reverse_discovery_evaluation_is_read_only_and_settles_three_horizons(monkeypatch, tmp_path):
    _use_temp_db(monkeypatch, tmp_path)
    upsert_trade_calendar_records(_calendar(), source_id="test/calendar", quality_status="passed")
    _insert_choice_members(
        [
            {"sector_type": "concept", "sector_code": "BK001", "sector_name": "测试板块", "stock_code": "000001", "as_of_date": "2026-08-01", "is_member": True},
            {"sector_type": "concept", "sector_code": "BK001", "sector_name": "测试板块", "stock_code": "000002", "as_of_date": "2026-08-01", "is_member": True},
        ],
    )
    upsert_stock_daily_records([*_daily_rows("000001", 1), *_daily_rows("000002", 2)], source_id="tushare/daily", quality_status="passed")
    upsert_benchmark_daily_records(
        [{"trade_date": f"2026-08-{day:02d}", "close": 100 + day} for day in range(2, 23)],
        benchmark_code="000300.SH",
        source_id="test/benchmark",
        quality_status="passed",
    )
    persist_sector_anomaly_snapshot(
        {
            "trade_date": "2026-08-01",
            "sector_id": "concept:BK001",
            "sector_type": "concept",
            "sector_code": "BK001",
            "sector_name": "测试板块",
            "profile_id": "market_confirmation",
            "anomaly_score": 70,
            "capital_score": 60,
            "quality_status": "passed",
            "missing_items": [],
            "future_data_used": False,
        },
        sector_id="concept:BK001",
    )

    result = evaluate_historical_reverse_discovery(start_date="2026-08-01", end_date="2026-08-01")

    assert result["status"] == "passed"
    assert result["signal_count"] == 1
    assert result["input_contract"]["writes_performed"] is False
    assert result["input_contract"]["future_data_used"] is False
    assert result["by_horizon"]["5"]["status"] == "passed"
    assert result["by_horizon"]["10"]["status"] == "passed"
    assert result["by_horizon"]["20"]["status"] == "passed"
    assert result["signals"][0]["horizons"][0]["settled_member_count"] == 2


def test_historical_reverse_discovery_evaluation_reports_missing_membership_without_fabricating(monkeypatch, tmp_path):
    _use_temp_db(monkeypatch, tmp_path)
    persist_sector_anomaly_snapshot(
        {
            "trade_date": "2026-08-01",
            "sector_id": "concept:BK002",
            "sector_type": "concept",
            "sector_code": "BK002",
            "sector_name": "缺成分板块",
            "profile_id": "market_confirmation",
            "anomaly_score": 70,
            "capital_score": 60,
            "quality_status": "passed",
            "missing_items": [],
            "future_data_used": False,
        },
        sector_id="concept:BK002",
    )

    result = evaluate_historical_reverse_discovery(start_date="2026-08-01", end_date="2026-08-01")

    assert result["status"] == "partial"
    assert result["signals"][0]["membership_status"] == "missing"
    assert result["signals"][0]["horizons"][0]["status"] == "insufficient_data"
    assert result["missing_reasons"]["historical_membership_missing"] == 1


def test_historical_reverse_discovery_evaluation_requires_supported_horizons(monkeypatch, tmp_path):
    _use_temp_db(monkeypatch, tmp_path)

    try:
        evaluate_historical_reverse_discovery(
            start_date="2026-08-01",
            end_date="2026-08-01",
            horizons=(5, 10),
        )
    except ValueError as exc:
        assert "T+5" in str(exc)
    else:
        raise AssertionError("unsupported horizons should be rejected")


def test_historical_industry_members_ignore_legacy_interval_facts(monkeypatch, tmp_path):
    _use_temp_db(monkeypatch, tmp_path)
    conn = get_conn()
    try:
        conn.executemany(
            """
            INSERT INTO sector_membership_interval_v2
            (interval_id, sector_id, sector_type, sector_code, sector_name,
             stock_code, stock_name, in_date, out_date, is_current, source_id,
             source_run_id, fetched_at, data_version, quality_status, raw_json)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            [
                (
                    "sw-interval", "industry:801010.SI", "industry", "801010.SI", "申万农林牧渔",
                    "000001", "测试股票", "2024-01-01", None, 1, "tushare/index_member_all",
                    "run-sw", "2026-09-10T00:00:00+00:00", "test", "verified",
                    '{"membership_level":"l3"}',
                ),
                (
                    "ths-interval", "industry:801010.SI", "industry", "801010.SI", "错误当前来源",
                    "000002", "错误股票", "2024-01-01", None, 1, "tushare/ths_member",
                    "run-ths", "2026-09-10T00:00:00+00:00", "test", "verified",
                    '{"membership_level":"l3"}',
                ),
            ],
        )
        conn.commit()
        result = _load_sector_members(conn, "industry:801010.SI", "2026-08-01")
    finally:
        conn.close()

    assert result == []


def test_portfolio_drawdown_aggregates_members_by_trade_date():
    rows = {
        "000001": [
            {"trade_date": "2026-08-02", "close": 12},
            {"trade_date": "2026-08-03", "close": 9},
        ],
        "000002": [
            {"trade_date": "2026-08-02", "close": 10},
            {"trade_date": "2026-08-03", "close": 10},
        ],
    }
    reviews = [
        {"stock_code": "000001", "status": "settled", "entry_trade_date": "2026-08-02", "entry_price": 10, "exit_trade_date": "2026-08-03", "exit_price": 9},
        {"stock_code": "000002", "status": "settled", "entry_trade_date": "2026-08-02", "entry_price": 10, "exit_trade_date": "2026-08-03", "exit_price": 10},
    ]

    assert _portfolio_drawdown(rows, reviews) == -13.6364


def test_historical_reverse_discovery_comparison_reuses_facts_without_writes(monkeypatch, tmp_path):
    _use_temp_db(monkeypatch, tmp_path)
    upsert_trade_calendar_records(_calendar(), source_id="test/calendar", quality_status="passed")
    _insert_choice_members(
        [
            {"sector_type": "concept", "sector_code": "BK001", "sector_name": "测试板块", "stock_code": "000001", "as_of_date": "2026-08-01", "is_member": True},
        ],
    )
    upsert_stock_daily_records(_daily_rows("000001", 1), source_id="tushare/daily", quality_status="passed")
    upsert_benchmark_daily_records(
        [{"trade_date": f"2026-08-{day:02d}", "close": 100 + day} for day in range(2, 23)],
        benchmark_code="000300.SH",
        source_id="test/benchmark",
        quality_status="passed",
    )
    persist_sector_anomaly_snapshot(
        {
            "trade_date": "2026-08-01",
            "sector_id": "concept:BK001",
            "sector_type": "concept",
            "sector_code": "BK001",
            "sector_name": "测试板块",
            "profile_id": "market_confirmation",
            "anomaly_score": 70,
            "capital_score": 60,
            "quality_status": "passed",
            "missing_items": [],
            "future_data_used": False,
        },
        sector_id="concept:BK001",
    )

    result = compare_historical_reverse_discovery(
        start_date="2026-08-01",
        end_date="2026-08-01",
        sector_type="concept",
        profile_ids=("market_confirmation", "conservative"),
        thresholds=(55, 75),
    )

    cells = {(item["profile_id"], item["min_signal_score"]): item for item in result["cells"]}
    assert result["input_contract"]["same_source_facts"] is True
    assert result["input_contract"]["writes_performed"] is False
    assert result["status"] == "partial"
    assert cells[("market_confirmation", 55.0)]["signal_count"] == 1
    assert cells[("market_confirmation", 75.0)]["signal_count"] == 0
    assert cells[("market_confirmation", 75.0)]["coverage"]["member_stock_count"] == 0
    inference = cells[("market_confirmation", 55.0)]["statistical_inference"]
    assert inference["version"] == "research_statistical_inference_rule_v1"
    assert inference["horizons"]["5"]["sample_count"] == 1
    assert inference["horizons"]["5"]["status"] == "insufficient"
    assert cells[("conservative", 55.0)]["status"] == "blocked"
