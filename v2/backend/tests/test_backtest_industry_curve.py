from fastapi.testclient import TestClient
from pathlib import Path

from app.backtests.industry_curve import _load_intervals, build_daily_industry_curve
from app.main import app
from app.db import connection
from app.db.connection import get_conn, init_db
from app.market_universe.sector_source_contract import CHOICE_SECTOR_SOURCE_ID, THS_MEMBER_SOURCE_ID


def _intervals(stock_code: str) -> list[dict]:
    return [
        {
            "stock_code": stock_code,
            "sector_code": "L3",
            "sector_name": "Test Industry",
            "in_date": "2026-01-02",
            "out_date": None,
            "source_id": "test/industry",
            "raw_json": '{"membership_level":"l3"}',
        }
    ]


def _positions() -> list[dict]:
    return [
        {
            "stock_code": "000001",
            "weight": 0.5,
            "actual_entry_date": "2026-01-02",
        },
        {
            "stock_code": "000002",
            "weight": 0.5,
            "actual_entry_date": "2026-01-02",
        },
    ]


def test_daily_industry_curve_reconciles_fixed_weight_returns():
    result = build_daily_industry_curve(
        positions=_positions(),
        open_dates=["2026-01-02", "2026-01-05"],
        daily_prices=[
            (
                "2026-01-02",
                {
                    "000001": {"open": 10.0, "close": 11.0, "source_id": "test/price"},
                    "000002": {"open": 20.0, "close": 19.0, "source_id": "test/price"},
                },
            ),
            (
                "2026-01-05",
                {
                    "000001": {"close": 12.0, "source_id": "test/price"},
                    "000002": {"close": 18.0, "source_id": "test/price"},
                },
            ),
        ],
        intervals_by_stock={"000001": _intervals("000001"), "000002": _intervals("000002")},
        level="l3",
    )

    assert result["status"] == "ready"
    assert len(result["daily_summary"]) == 2
    first = result["rows"][0]
    assert first["weight_pct"] == 100.0
    assert round(first["contribution_pct"], 6) == 2.5
    assert round(first["industry_return_pct"], 6) == 2.5
    assert result["daily_summary"][0]["stale_mark_count"] == 0


def test_daily_industry_curve_marks_stale_price_without_fabricating_return():
    result = build_daily_industry_curve(
        positions=_positions(),
        open_dates=["2026-01-02", "2026-01-05"],
        daily_prices=[
            (
                "2026-01-02",
                {
                    "000001": {"open": 10.0, "close": 10.0},
                    "000002": {"open": 20.0, "close": 20.0},
                },
            ),
            ("2026-01-05", {"000001": {}, "000002": {}}),
        ],
        intervals_by_stock={"000001": _intervals("000001"), "000002": _intervals("000002")},
    )

    assert result["status"] == "ready"
    assert result["daily_summary"][1]["stale_mark_count"] == 2
    assert result["daily_summary"][1]["quality_status"] == "partial"
    assert all(row["contribution_pct"] == 0.0 for row in result["rows"] if row["trade_date"] == "2026-01-05")


def test_daily_industry_curve_blocks_when_entry_price_is_missing():
    result = build_daily_industry_curve(
        positions=_positions(),
        open_dates=["2026-01-02"],
        daily_prices=[("2026-01-02", {"000001": {"close": 10.0}})],
        intervals_by_stock={"000001": _intervals("000001"), "000002": _intervals("000002")},
    )

    assert result["status"] == "blocked"
    assert result["rows"] == []
    assert result["reason"] == "industry_curve_price_or_membership_gap"


def test_daily_industry_curve_partial_mode_uses_explicit_unclassified_bucket():
    result = build_daily_industry_curve(
        positions=_positions(),
        open_dates=["2026-01-02"],
        daily_prices=[
            (
                "2026-01-02",
                {
                    "000001": {"open": 10.0, "close": 11.0},
                    "000002": {"open": 20.0, "close": 18.0},
                },
            )
        ],
        intervals_by_stock={"000001": _intervals("000001")},
        mode="partial",
    )

    assert result["status"] == "partial"
    assert result["strict_ready"] is False
    rows = {row["sector_code"]: row for row in result["rows"]}
    assert rows["__unclassified__"]["sector_name"] == "待归属行业"
    assert rows["__unclassified__"]["classification_status"] == "unresolved"
    assert rows["__unclassified__"]["position_count"] == 1
    assert rows["__unclassified__"]["unresolved_membership_count"] == 1
    assert rows["__unclassified__"]["source_ids"] == ["unresolved/historical_membership"]
    assert round(sum(row["contribution_pct"] for row in rows.values()), 6) == 0.0
    assert result["daily_summary"][0]["unresolved_membership_count"] == 1
    assert result["daily_summary"][0]["quality_status"] == "partial"
    assert result["unresolved_membership_pair_count"] == 1


def test_daily_industry_curve_splits_choice_multi_membership_weight():
    intervals = [
        {
            "stock_code": "000001",
            "sector_code": "L3A",
            "sector_name": "三级A",
            "in_date": "2026-01-02",
            "out_date": None,
            "source_id": "choice/sector",
            "raw_json": '{"membership_level":"l3"}',
        },
        {
            "stock_code": "000001",
            "sector_code": "L3B",
            "sector_name": "三级B",
            "in_date": "2026-01-02",
            "out_date": None,
            "source_id": "choice/sector",
            "raw_json": '{"membership_level":"l3"}',
        },
    ]
    result = build_daily_industry_curve(
        positions=[{"stock_code": "000001", "weight": 1.0, "actual_entry_date": "2026-01-02"}],
        open_dates=["2026-01-02"],
        daily_prices=[("2026-01-02", {"000001": {"open": 10.0, "close": 12.0}})],
        intervals_by_stock={"000001": intervals},
    )

    assert result["status"] == "ready"
    assert {row["sector_code"] for row in result["rows"]} == {"L3A", "L3B"}
    assert sum(row["weight_pct"] for row in result["rows"]) == 100.0
    assert round(sum(row["contribution_pct"] for row in result["rows"]), 6) == 20.0
    assert result["provenance"]["taxonomy"] == "choice"


def test_daily_industry_curve_api_exposes_level(monkeypatch):
    monkeypatch.setattr(
        "app.api.backtests.get_static_backtest_industry_curve",
        lambda run_id, *, level, mode: {
            "run_id": run_id,
            "level": level,
            "mode": mode,
            "status": "blocked",
            "strict_ready": False,
            "rows": [],
        },
    )

    response = TestClient(app).get(
        "/api/v2/backtests/static/demo/industry-curve?level=l2&mode=partial"
    )

    assert response.status_code == 200
    assert response.json()["data"]["run_id"] == "demo"
    assert response.json()["data"]["level"] == "l2"
    assert response.json()["data"]["mode"] == "partial"


def test_curve_interval_loader_uses_choice_and_excludes_current_ths_facts(monkeypatch, tmp_path: Path):
    monkeypatch.setattr(connection, "get_v2_db_path", lambda: tmp_path / "curve_sources.db")
    init_db()
    conn = get_conn()
    try:
        rows = [
            (
                "choice-interval", "industry:004001", "industry", "004001", "Choice行业",
                "000001", "测试股票", "2024-01-01", None, 1, CHOICE_SECTOR_SOURCE_ID,
                "run-choice", "2026-09-10T00:00:00+00:00", "test", "verified",
                '{"membership_level":"l3"}',
            ),
            (
                "ths-interval", "industry:884001.TI", "industry", "884001.TI", "同花顺行业",
                "000001", "测试股票", "2024-01-01", None, 1, THS_MEMBER_SOURCE_ID,
                "run-ths", "2026-09-10T00:00:00+00:00", "test", "verified",
                '{"membership_level":"l3"}',
            ),
        ]
        conn.executemany(
            """
            INSERT INTO sector_membership_interval_v2
            (interval_id, sector_id, sector_type, sector_code, sector_name,
             stock_code, stock_name, in_date, out_date, is_current, source_id,
             source_run_id, fetched_at, data_version, quality_status, raw_json)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            rows,
        )
        conn.commit()
    finally:
        conn.close()

    result = _load_intervals(["000001"], "2026-01-01", "2026-01-05")

    assert [row["source_id"] for row in result["000001"]] == [CHOICE_SECTOR_SOURCE_ID]
