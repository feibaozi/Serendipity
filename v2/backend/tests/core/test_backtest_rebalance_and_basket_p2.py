"""Core unit tests for SOP 11 Package P2: QDC basket resolver, domain coverage, and periodic rebalancing."""
from __future__ import annotations

from pathlib import Path
import sqlite3

import pytest

from app.api import backtests as backtests_api
from app.backtests.basket_resolver import get_domain_qdc_coverage, resolve_backtest_basket
from app.backtests.static_executor import (
    A_SHARE_FACT_CHECK_V2_CONSTRAINT_MODEL,
    SIMPLE_BPS_COST_MODEL,
    _build_rebalanced_valuation,
    _select_rebalance_dates,
)
from app.platform_data.market_store import initialize_market_store

pytestmark = pytest.mark.core


def _seed_qdc_market(db_path: Path) -> None:
    initialize_market_store(db_path)
    conn = sqlite3.connect(str(db_path))
    try:
        conn.execute(
            """
            INSERT INTO dataset_publication
            (id, domain, batch_key, fingerprint, manifest_json, source_min_day, source_max_day, inserted, revised, unchanged)
            VALUES (1, 'stock_daily', 'b1', 'fp1', '{}', '2026-06-01', '2026-07-31', 10, 0, 0)
            """
        )
        # 3 A-share instruments: 600519 (good), 000001 (high PE / low ROE), 600289 (ST)
        conn.executemany(
            """
            INSERT INTO instrument_identity (instrument_id, publication_id, code6, market, name, is_a_share)
            VALUES (?, 1, ?, ?, ?, 1)
            """,
            [
                ("600519.XSHG", "600519", "SH", "贵州茅台"),
                ("000001.XSHE", "000001", "SZ", "平安银行"),
                ("600289.XSHG", "600289", "SH", "ST信通"),
            ],
        )
        # ST window for 600289
        conn.execute(
            "INSERT INTO stock_st (instrument_id, start_day, origin, publication_id, end_day) VALUES ('600289.XSHG', '2026-01-01', 'qdc', 1, NULL)"
        )
        # Daily bars on 2026-06-15
        conn.executemany(
            """
            INSERT INTO stock_daily (instrument_id, trade_day, publication_id, open, high, low, close, volume_shares, amount_yuan)
            VALUES (?, '2026-06-15', 1, ?, ?, ?, ?, 1000000, ?)
            """,
            [
                ("600519.XSHG", 1500.0, 1520.0, 1490.0, 1510.0, 5_000_000_000.0),
                ("000001.XSHE", 10.0, 10.5, 9.9, 10.2, 1_000_000_000.0),
                ("600289.XSHG", 5.0, 5.1, 4.9, 5.0, 200_000_000.0),
            ],
        )
        # Valuation on 2026-06-15 (and a future 2026-06-20 row that must be ignored for entry_date=2026-06-15)
        conn.executemany(
            "INSERT INTO stock_valuation_daily (instrument_id, trade_day, publication_id, close, pe_ttm, pb) VALUES (?, ?, 1, ?, ?, ?)",
            [
                ("600519.XSHG", "2026-06-15", 1510.0, 22.5, 6.8),
                ("000001.XSHE", "2026-06-15", 10.2, 48.0, 0.7),
                ("000001.XSHE", "2026-06-20", 10.0, 5.0, 0.6),  # future row must not leak!
                ("600289.XSHG", "2026-06-15", 5.0, 15.0, 1.2),
            ],
        )
        # Financial
        conn.executemany(
            "INSERT INTO stock_financial_current (instrument_id, report_period, publication_id, notice_date, weighted_roe_pct) VALUES (?, '2026-03-31', 1, '2026-04-28', ?)",
            [
                ("600519.XSHG", 24.5),
                ("000001.XSHE", 8.2),
                ("600289.XSHG", 12.0),
            ],
        )
        # Mainflow
        conn.executemany(
            "INSERT INTO stock_mainflow_daily (instrument_id, trade_day, publication_id, main_net_amount, main_net_ratio) VALUES (?, '2026-06-15', 1, ?, ?)",
            [
                ("600519.XSHG", 120_000_000.0, 2.4),
                ("000001.XSHE", -30_000_000.0, -3.0),
                ("600289.XSHG", 5_000_000.0, 2.5),
            ],
        )
        # Eastmoney board BK0145.DC
        conn.execute(
            "INSERT INTO board_directory (system, board_code, trade_day, publication_id, name, classification, directory_pct) VALUES ('eastmoney', 'BK0145.DC', '2026-06-15', 1, '白酒板块', 'industry', 1.8)"
        )
        conn.execute(
            "INSERT INTO board_member_set (system, board_code, trade_day, publication_id, member_set_hash, observed_member_count, expected_member_count) VALUES ('eastmoney', 'BK0145.DC', '2026-06-15', 1, 'h1', 3, NULL)"
        )
        conn.executemany(
            "INSERT INTO board_member (member_set_hash, member_code) VALUES ('h1', ?)",
            [("600519.SH",), ("000001.SZ",), ("600289.SH",)],
        )
        conn.commit()
    finally:
        conn.close()


def test_resolve_basket_eastmoney_board_and_filters(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    db_path = tmp_path / "qdc_market.sqlite"
    _seed_qdc_market(db_path)
    monkeypatch.setenv("SERENDIPITY_MARKET_DB", str(db_path))

    # Endpoint check with PE <= 30, ROE >= 10, main_net_ratio >= 0, exclude_st=True
    resp = backtests_api.backtest_resolve_basket(
        backtests_api.ResolveBasketRequest(
            source_type="eastmoney_board",
            board_code="BK0145",
            entry_date="2026-06-15",
            exclude_st=True,
            pe_ttm_max=30.0,
            roe_min=10.0,
            main_net_ratio_min=0.0,
        )
    )
    assert resp.ok is True
    assert resp.data is not None
    assert resp.data["symbols"] == ["600519"]
    assert resp.data["selected_count"] == 1
    assert resp.data["excluded_count"] == 2
    assert resp.data["source_meta"]["expected_member_count"] is None
    assert resp.data["source_meta"]["member_ranking_ready"] is False
    excluded_map = {item["stock_code"]: item["reasons"] for item in resp.data["excluded_items"]}
    assert "st_excluded" in excluded_map["600289"]
    # 000001 future PE=5.0 on 2026-06-20 must NOT leak; on 2026-06-15 PE=48.0 > 30
    assert "pe_ttm_filtered" in excluded_map["000001"]
    assert "roe_filtered" in excluded_map["000001"]
    assert "mainflow_filtered" in excluded_map["000001"]

    # Without filters & exclude_st=False returns all 3
    all_res = resolve_backtest_basket(
        source_type="eastmoney_board",
        board_code="BK0145.DC",
        entry_date="2026-06-15",
        exclude_st=False,
    )
    assert set(all_res["symbols"]) == {"600519", "000001", "600289"}


def test_domain_qdc_coverage_readonly(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    db_path = tmp_path / "qdc_market.sqlite"
    _seed_qdc_market(db_path)
    monkeypatch.setenv("SERENDIPITY_MARKET_DB", str(db_path))
    monkeypatch.setattr(
        "app.backtests.basket_resolver.load_domain_config",
        lambda domain_id: {"themes": [{"theme_id": "t1", "stocks": ["600519", "999999"]}]},
    )

    cov = get_domain_qdc_coverage("demo_domain")
    assert cov["store_ready"] is True
    assert cov["total_stocks"] == 2
    assert cov["daily_covered_count"] == 1
    assert cov["daily_coverage_pct"] == 50.0
    assert cov["missing_daily"] == ["999999"]
    assert cov["latest_trade_day"] == "2026-06-15"
    assert cov["latest_report_period"] == "2026-03-31"


def test_rebalance_weekly_and_monthly_with_v2_limit_blocking() -> None:
    # Span across weeks and across June -> July boundary
    open_dates = [
        "2026-06-22",  # Mon W26 (entry)
        "2026-06-26",  # Fri W26
        "2026-06-29",  # Mon W27 (weekly trigger)
        "2026-07-01",  # Wed W27 (monthly trigger)
        "2026-07-06",  # Mon W28 (weekly trigger)
    ]
    assert _select_rebalance_dates(open_dates, "weekly") == {"2026-06-29", "2026-07-06"}
    assert _select_rebalance_dates(open_dates, "monthly") == {"2026-07-01"}

    members = [
        {"stock_code": "600519", "canonical_name": "贵州茅台"},
        {"stock_code": "000001", "canonical_name": "平安银行"},
    ]
    # 600519 doubles while 000001 stays flat -> triggers rebalance selling 600519 and buying 000001
    prices = {}
    for d, p1, p2 in [
        ("2026-06-22", 100.0, 100.0),
        ("2026-06-26", 150.0, 100.0),
        ("2026-06-29", 200.0, 100.0),
        ("2026-07-01", 200.0, 100.0),
        ("2026-07-06", 200.0, 120.0),
    ]:
        prices[("600519", d)] = {"open": p1, "close": p1, "quality_status": "passed", "source_id": "qdc"}
        prices[("000001", d)] = {"open": p2, "close": p2, "quality_status": "passed", "source_id": "qdc"}

    # 1. Monthly rebalance without blocks -> positive turnover and rebalance cost
    _, curve_m, summary_m = _build_rebalanced_valuation(
        members,
        open_dates,
        prices,
        rebalance_frequency="monthly",
        cost_model=SIMPLE_BPS_COST_MODEL,
        buy_cost_bps=10.0,
        sell_cost_bps=10.0,
        slippage_bps=5.0,
        enforce_v2_constraints=True,
    )
    assert len(curve_m) == len(open_dates)
    rb = summary_m["rebalance_summary"]
    assert rb["rebalance_frequency"] == "monthly"
    assert rb["rebalance_dates"] == ["2026-07-01"]
    assert rb["total_turnover"] > 0.0
    assert rb["rebalance_cost_value"] > 0.0
    assert rb["blocked_order_count"] == 0
    assert rb["future_data_used"] is False

    # 2. Monthly rebalance WITH limit_down on 600519 (cannot sell) & limit_up on 000001 (cannot buy)
    _, _, summary_blocked = _build_rebalanced_valuation(
        members,
        open_dates,
        prices,
        rebalance_frequency="monthly",
        cost_model=SIMPLE_BPS_COST_MODEL,
        buy_cost_bps=10.0,
        sell_cost_bps=10.0,
        slippage_bps=5.0,
        enforce_v2_constraints=True,
        qdc_limit_status={
            ("600519", "2026-07-01"): {"close_limit_down": 1},
            ("000001", "2026-07-01"): {"close_limit_up": 1},
        },
    )
    rb_blocked = summary_blocked["rebalance_summary"]
    assert rb_blocked["blocked_order_count"] >= 1
    assert any(o["stock_code"] == "600519" and o["reason"] == "limit_down" for o in rb_blocked["blocked_orders"])
    assert rb_blocked["total_turnover"] == 0.0

    # Verify StaticBacktestRequest defaults to buy_and_hold (100% backwards-compatible)
    req = backtests_api.StaticBacktestRequest(entry_date="2026-06-22", end_date="2026-07-06")
    assert req.rebalance_frequency == "buy_and_hold"
    assert A_SHARE_FACT_CHECK_V2_CONSTRAINT_MODEL == "a_share_fact_check_v2"
