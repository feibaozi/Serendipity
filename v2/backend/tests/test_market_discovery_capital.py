from pathlib import Path

from app.data_history.stock_daily import upsert_stock_daily_records
from app.data_history.trade_calendar import upsert_trade_calendar_records
from app.db import connection
from app.db.connection import get_conn, init_db
from app.market_discovery.capital import (
    calculate_capital_score,
    calculate_flow_breadth,
    calculate_flow_persistence,
    calculate_flow_turnover_ratio,
    calculate_leader_flow_consistency,
    calculate_net_flow_strength,
    calculate_price_flow_divergence,
    calculate_sector_capital,
)
from app.market_universe.sector_source_contract import CHOICE_SECTOR_SOURCE_ID


def _use_temp_db(monkeypatch, tmp_path: Path) -> None:
    monkeypatch.setattr(connection, "get_v2_db_path", lambda: tmp_path / "market-discovery-capital.db")
    init_db()


def test_capital_rules_are_explicit_and_missing_values_are_excluded():
    assert calculate_net_flow_strength(20, [10, 10, 10])["normalized_value"] > 50
    assert calculate_flow_turnover_ratio(10, 100)["normalized_value"] == 75.0
    assert calculate_flow_persistence([1, -1, 2, 3, 4])["normalized_value"] == 80.0
    assert calculate_flow_breadth([1, -1, 2])["normalized_value"] == 66.6667
    assert calculate_leader_flow_consistency(8, 10)["normalized_value"] == 92.0
    assert calculate_price_flow_divergence(3, -1)["normalized_value"] == 0.0
    result = calculate_capital_score({"net_flow_strength": 80, "flow_breadth": None})
    assert result["score"] == 80.0
    assert result["used_weight"] == 0.3
    assert result["status"] == "partial"


def test_sector_capital_uses_strict_point_in_time_members_and_direct_units(monkeypatch, tmp_path):
    _use_temp_db(monkeypatch, tmp_path)
    dates = [f"2026-08-{day:02d}" for day in range(1, 22)]
    upsert_trade_calendar_records(
        [{"trade_date": value, "is_open": 1} for value in dates],
        source_id="test/calendar",
        quality_status="passed",
    )
    conn = get_conn()
    try:
        now = "2026-08-21T15:00:00+00:00"
        conn.execute(
            """
            INSERT INTO choice_sector_registry_v2
            (sector_id, sector_type, sector_code, canonical_name, name_aliases_json,
             market, source_id, fetched_at, data_version, quality_status, raw_json, updated_at)
            VALUES ('concept:BK001', 'concept', 'BK001', 'AI Hardware', '[]', 'CN_A_SHARE', ?, ?, 'test', 'verified', '{}', ?)
            """,
            (CHOICE_SECTOR_SOURCE_ID, now, now),
        )
        conn.executemany(
            """
            INSERT INTO choice_sector_membership_v2
            (sector_id, sector_type, sector_code, stock_code, as_of_date, is_member,
             source_id, source_run_id, fetched_at, data_version, quality_status, raw_json)
            VALUES ('concept:BK001', 'concept', 'BK001', '000001', ?, 1, ?, 'test', ?, 'test', 'verified', '{}')
            """,
            [(value, CHOICE_SECTOR_SOURCE_ID, now) for value in dates],
        )
        conn.executemany(
            """
            INSERT INTO sector_daily_canonical_v2
            (trade_date, sector_id, sector_type, sector_code, sector_name,
             pct_change, amount, volume, turnover, stock_count, observed_stock_count,
             missing_stock_count, leader_stock_code, leader_stock_name, member_source_id,
             membership_as_of_date, stock_daily_source_id, calculation_method,
             coverage_pct, quality_status, data_version, evidence_json, calculated_at)
            VALUES (?, 'concept:BK001', 'concept', 'BK001', 'AI Hardware', 2.0, 200.0, 20.0,
                    20.0, 1, 1, 0, '000001', '测试股', ?, ?, 'tushare/daily',
                    'equal_weight_constituent_return_v1', 100.0, 'passed', 'test', '{}', ?)
            """,
            [(value, CHOICE_SECTOR_SOURCE_ID, value, now) for value in dates],
        )
        conn.commit()
    finally:
        conn.close()
    upsert_stock_daily_records(
        [
            {
                "stock_code": "000001",
                "trade_date": value,
                "close": 10.0,
                "pct_change": 2.0,
                "amount": 200.0,
                "volume": 20.0,
            }
            for value in dates
        ],
        source_id="tushare/daily",
        quality_status="passed",
    )
    conn = get_conn()
    try:
        conn.executemany(
            """
            INSERT INTO stock_moneyflow_daily_v2
            (trade_date, stock_code, net_mf_amount, amount_unit, source_id,
             fetched_at, data_version, quality_status, raw_json)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, '{}')
            """,
            [
                (value, "000001", 10.0, "source_native", "tushare/moneyflow", f"{value}T16:00:00Z", "test", "passed")
                for value in dates
            ],
        )
        conn.commit()
    finally:
        conn.close()

    result = calculate_sector_capital("2026-08-21", sector_type="concept", sector_code="BK001")
    assert result["capital_data_mode"] == "direct"
    assert result["capital_score"] is not None
    assert result["quality_status"] == "passed"
    assert result["capital_input_summary"]["target_flow_observed_count"] == 1
    assert result["capital_input_summary"]["target_net_flow_cny"] == 100000.0
    assert result["capital_input_summary"]["turnover_cny"] == 200000.0
    assert result["future_data_used"] is False
