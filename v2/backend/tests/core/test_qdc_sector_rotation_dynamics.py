from __future__ import annotations

import sqlite3
from pathlib import Path

import pytest

from app.api.market_discovery import get_market_discovery_qdc_sector_rotation_dynamics
from app.platform_data.market_store import initialize_market_store
from app.platform_data.query_facade import get_qdc_sector_rotation_dynamics

pytestmark = pytest.mark.core


def _seed_dynamics_fixture(store_path: Path) -> None:
    initialize_market_store(store_path)
    conn = sqlite3.connect(str(store_path))
    try:
        days = [f"2026-04-{d:02d}" for d in range(1, 26)]  # 25 trading days
        pub = "pub-dyn-test"

        # Benchmark 000300.XSHG flat around 4000 (+0.1% per day)
        bench = 4000.0
        for day in days:
            conn.execute(
                """
                INSERT INTO index_daily(index_code, trade_day, publication_id, open, high, low, close, volume, amount)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                ("000300.XSHG", day, pub, bench, bench, bench, bench, 1e9, 1e11),
            )
            bench *= 1.001

        # 8 boards: 6 industry + 2 concept
        boards = [
            ("BK0101.DC", "半导体设备", "industry", 0.018, 9.0e9),   # strong leader
            ("BK0102.DC", "人形机器人", "industry", 0.012, 8.0e9),   # rising accelerating
            ("BK0103.DC", "银行", "industry", 0.002, 7.0e9),         # steady
            ("BK0104.DC", "煤炭开采", "industry", -0.002, 5.0e9),    # weak
            ("BK0105.DC", "地产", "industry", -0.011, 4.0e9),        # lagging
            ("BK0106.DC", "白酒", "industry", -0.008, 6.0e9),        # lagging
            ("BK0801.DC", "算力概念", "concept", 0.022, 11.0e9),     # concept top leader
            ("BK0802.DC", "低空经济", "concept", 0.006, 4.5e9),      # concept mid
            ("BK0596.DC", "融资融券", "concept", 0.001, 90.0e9),     # broad meta-tag (filtered when exclude_meta_boards=True)
        ]

        for code, name, cls, _, _ in boards:
            conn.execute(
                """
                INSERT INTO board_directory(system, board_code, trade_day, publication_id, name, classification, directory_pct)
                VALUES ('eastmoney', ?, '2026-04-25', ?, ?, ?, 0.0)
                """,
                (code, pub, name, cls),
            )

        for code, _, _, base_drift, base_amt in boards:
            close = 1000.0
            for idx, day in enumerate(days):
                # Make BK0102 accelerate in second half so fastest_riser is clear
                if code == "BK0102.DC":
                    daily_r = -0.006 if idx < 13 else 0.026
                elif code == "BK0101.DC":
                    daily_r = 0.020 if idx < 15 else 0.004
                else:
                    daily_r = base_drift + (0.002 if idx % 2 == 0 else -0.001)
                close *= 1.0 + daily_r
                pct = round(daily_r * 100.0, 2)
                conn.execute(
                    """
                    INSERT INTO board_daily(system, board_code, trade_day, publication_id, open, high, low, close, price_pct, volume, amount)
                    VALUES ('eastmoney', ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (code, day, pub, close, close, close, close, pct, 1e7, base_amt),
                )
        conn.commit()
    finally:
        conn.close()


def test_rotation_dynamics_industry_vs_all_and_rrg_speed(tmp_path: Path) -> None:
    store_path = tmp_path / "qdc_market.sqlite"
    _seed_dynamics_fixture(store_path)

    ind_res = get_qdc_sector_rotation_dynamics(
        trade_date="2026-04-25",
        sector_type="industry",
        window_days=15,
        top_n=10,
        select_by="amount",
        store_path=store_path,
    )
    assert ind_res["trade_date"] == "2026-04-25"
    assert ind_res["sector_type"] == "industry"
    assert ind_res["total_boards"] == 6
    assert len(ind_res["days"]) == 15
    assert len(ind_res["boards"]) == 6
    assert ind_res["expected_member_count"] is None
    assert ind_res["member_ranking_ready"] is False

    # Verify RRG trajectories & quadrants
    by_code = {b["board_code"]: b for b in ind_res["boards"]}
    robot = by_code["BK0102.DC"]
    realty = by_code["BK0105.DC"]
    assert len(robot["points"]) == 15
    assert robot["latest_rs_ratio"] is not None and robot["latest_rs_ratio"] > 100.0
    assert robot["latest_quadrant"] == "leading"
    assert realty["latest_rs_ratio"] is not None and realty["latest_rs_ratio"] < 100.0
    assert realty["latest_quadrant"] in {"lagging", "improving"}

    # Verify market-wide speed & crowding series
    assert len(ind_res["speed_series"]) == 15
    latest_speed_pt = ind_res["speed_series"][-1]
    assert latest_speed_pt["rotation_speed"] is not None
    assert 0.0 <= latest_speed_pt["rotation_speed"] <= 100.0
    assert latest_speed_pt["top5_crowding_pct"] is not None
    assert 50.0 < latest_speed_pt["top5_crowding_pct"] <= 100.0
    assert ind_res["regime_summary"]["regime_code"] in {"crowded_mainline", "transition", "electric_fan"}

    # Calendar summary identifies rising robot board
    assert ind_res["calendar_summary"]["top3_king"] is not None
    assert ind_res["calendar_summary"]["fastest_riser"]["board_code"] == "BK0102.DC"

    # Switching to 'all' includes the 2 real concept boards and excludes meta-tag '融资融券' by default
    all_res = get_qdc_sector_rotation_dynamics(
        trade_date="2026-04-25",
        sector_type="all",
        window_days=15,
        top_n=10,
        select_by="amount",
        store_path=store_path,
    )
    assert all_res["total_boards"] == 8
    all_codes = {b["board_code"] for b in all_res["boards"]}
    assert "BK0801.DC" in all_codes
    assert "BK0802.DC" in all_codes
    assert "BK0596.DC" not in all_codes

    raw_all_res = get_qdc_sector_rotation_dynamics(
        trade_date="2026-04-25",
        sector_type="all",
        window_days=15,
        top_n=10,
        select_by="amount",
        exclude_meta_boards=False,
        store_path=store_path,
    )
    assert raw_all_res["total_boards"] == 9
    assert "BK0596.DC" in {b["board_code"] for b in raw_all_res["boards"]}


def test_rotation_dynamics_empty_date_and_api_handler(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    store_path = tmp_path / "qdc_market.sqlite"
    _seed_dynamics_fixture(store_path)

    empty_res = get_qdc_sector_rotation_dynamics(
        trade_date="2020-01-01",
        sector_type="industry",
        window_days=10,
        top_n=8,
        store_path=store_path,
    )
    assert empty_res["total_boards"] == 0
    assert empty_res["boards"] == []
    assert empty_res["regime_summary"]["regime_code"] == "unavailable"

    monkeypatch.setenv("SERENDIPITY_MARKET_DB", str(store_path))
    resp = get_market_discovery_qdc_sector_rotation_dynamics(
        trade_date="2026-04-25",
        sector_type="industry",
        window_days=10,
        top_n=8,
        select_by="ret_5d",
    )
    assert resp.ok is True
    assert resp.data is not None
    assert resp.data["total_boards"] == 6
    assert len(resp.data["days"]) == 10
